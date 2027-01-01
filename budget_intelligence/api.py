"""Local Budget Intelligence HTTP API. Run from the repository root."""
import json
import os
import sqlite3
from decimal import Decimal
from threading import Lock
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from . import analytics, okrs, planning
from .answers import Assistant
from .conversation import FollowUp, resolve
from .diagnostics import event, request_trace
from .retrieval import CONTRACT, LexicalIndex

State = Literal["AP", "TS"]
Sector = Literal["health", "education", "agriculture"]
Year = Literal["2021-22", "2022-23", "2023-24"]
Stage = Literal["BE", "RE", "actual"]
Period = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}(-[0-9]{2})?$")]


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Scope(Inputs):
    state: State | None = None
    sector: Sector | None = None


class FinanceFilter(Scope):
    fy: Year | None = None
    stage: Stage | None = None


class OutcomeFilter(Scope):
    period_type: Literal["calendar", "school", "crop"] | None = None
    period: Period | None = None


class Comparison(Inputs):
    sector: Sector
    state: State
    fy: Year
    stage: Stage
    compare_state: State | None = None
    compare_fy: Year | None = None
    compare_stage: Stage | None = None


class Question(Inputs):
    follow_up: FollowUp | None = None
    question: str = Field(min_length=1, max_length=1000)
    gemini: StrictBool = False
    gemini_planner: StrictBool = False
    verify_evidence: StrictBool = False


class Proposal(Inputs):
    state: State
    sector: Sector
    target_period: Period
    baseline_period: Period | None = None
    improvement: Decimal | None = Field(default=None, gt=0, le=100, decimal_places=4)
    focus: Literal["measurement", "outreach", "access"] = "measurement"
    contextual: StrictBool = False
    gemini: StrictBool = False


class Fact(BaseModel):
    state: State
    sector: str
    fy: Year
    stage: Stage
    inr: int
    crore: str
    citations: list[dict]


class Observation(BaseModel):
    state: State
    sector: Sector
    metric: str
    period_type: str
    period: str
    unit: str
    value: str
    direction: str
    achievement: str
    target_status: str
    source_id: str
    page: str
    check_id: str
    check_page: str
    check_value: str
    citations: list[dict]


class Difference(BaseModel):
    base: Fact
    current: Fact
    change_inr: int
    change_percent: Decimal | None
    execution_percent: Decimal | None = None


class PlanningScope(Inputs):
    state: State
    sector: Sector


class PlanningChoice(PlanningScope):
    baseline_period: Period | None = None


class Answer(BaseModel):
    planning_scopes: list[PlanningChoice] | None = None
    follow_up: FollowUp | None = None
    route: Literal["sql", "indicator", "retrieve", "abstain", "compare", "clarify"]
    missing_fields: list[str] | None = None
    planning: dict | None = None
    verification_status: str | None = None
    answer: str
    citations: list[dict]
    label: str | None = None
    context: list[str] | None = None
    limitation: str | None = None
    gemini_status: str | None = None
    passage: str | None = None


class ProposedOKR(BaseModel):
    status: Literal["PROPOSAL - human review required"]
    state: State
    sector: Sector
    objective: str
    proposed_owner: str
    key_result: str
    baseline: Observation
    proposed_target: dict
    measurement: str
    proposed_action: str
    action_method: str
    focus: str
    limitation: str
    additional_proposed_action: str | None = None
    planning_evidence: dict | None = None


class SharedAssistant(Assistant):
    """Serialize local model initialization and searches, never remote requests."""
    def __init__(self):
        super().__init__(expanded=os.getenv("BUDGET_PUBLICATIONS") == "1")
        self.lock = Lock()

    def search(self, question, scope):
        with self.lock:
            return super().search(question, scope)


async def check_parameters(request: Request):
    params = request.query_params
    if len(params.multi_items()) != len(params):
        raise HTTPException(422, "Supply each filter once.")
    if params and request.url.path not in ("/api/finance", "/api/outcomes", "/api/comparison",
                                          "/api/planning-evidence"):
        raise HTTPException(422, "This endpoint does not accept URL filters.")


app = FastAPI(title="Indian Budget Intelligence", version="0.1.0",
              dependencies=[Depends(check_parameters)])
assistant = SharedAssistant()


@app.middleware("http")
async def trace_http(request: Request, call_next):
    with request_trace() as request_id:
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        event("http", endpoint=getattr(request.scope.get("route"), "path", "unmatched"),
              status=response.status_code)
        return response


async def unavailable(request: Request, exc: Exception):
    event("evidence_unavailable", error_type=type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "Local evidence or retrieval unavailable."})


for error in (OSError, sqlite3.Error, ValueError, KeyError, RuntimeError, ImportError):
    app.add_exception_handler(error, unavailable)


def allow_generation(enabled):
    if enabled and os.getenv("BUDGET_ALLOW_GEMINI") != "1":
        raise HTTPException(403, "Gemini is disabled on this server.")


def corpus():
    return LexicalIndex.frozen(json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8")))


@app.get("/api/health")
def health():
    """Verify local evidence availability without loading BGE or contacting Gemini."""
    index = corpus()
    counts = (len(analytics.financial_facts()), len(analytics.indicators()),
              len(index.rows), len(index.keys))
    if counts != (54, 18, 24, 22):
        raise HTTPException(503, "Unexpected local evidence inventory.")
    if assistant.expanded:
        from .editions import load
        index = load()
        if (len(index.rows), len(index.keys)) != (40, 37):
            raise HTTPException(503, "Unexpected publication inventory.")
    return dict(evidence="ready", backend=assistant.method, search_loaded=assistant.dense is not None,
                publications_enabled=assistant.expanded,
                gemini_allowed=os.getenv("BUDGET_ALLOW_GEMINI") == "1")


@app.get("/api/coverage")
def coverage():
    """Describe financial groups, observation periods and documentary limits separately."""
    index = corpus()
    facts = analytics.financial_facts()
    observations = analytics.indicators()
    cells = []
    for state in okrs.STATES:
        for sector, group in analytics.GROUPS.items():
            for fy in analytics.YEARS:
                rows = [r for r in index.rows.values()
                        if (r["state"], r["sector"], r["document_fy"]) == (state, sector, fy)]
                roles = ["listing" if r["listing_only"] else r["role"] for r in rows]
                cells.append(dict(state=state, sector=sector, group=group, fy=fy,
                                  stages=[s for s in analytics.STAGES if (state, fy, sector, s) in facts],
                                  narrative_roles=roles,
                                  substantive=bool({"policy", "programme"}.intersection(roles))))
    periods = [{k: row[k] for k in ("state", "sector", "metric", "period_type", "period", "unit")}
               for row in observations.values()]
    return dict(cells=cells, indicators=periods, language="English", loans_included=False)


@app.get("/api/finance", response_model=list[Fact])
def finance(filters: Annotated[FinanceFilter, Query()]):
    """Validated RBI functional groups, nominal INR and crore. Loans excluded."""
    return [row for (state, fy, sector, stage), row in analytics.financial_facts().items()
            if filters.state in (None, state) and filters.sector in (None, sector)
            and filters.fy in (None, fy) and filters.stage in (None, stage)]


@app.get("/api/outcomes", response_model=list[Observation])
def outcomes(filters: Annotated[OutcomeFilter, Query()]):
    """A period label requires a calendar, school or crop period type."""
    if filters.period and not filters.period_type:
        raise HTTPException(422, "Specify period_type with period.")
    scope = filters.model_dump(exclude_none=True)
    rows = [r for r in analytics.indicators().values() if all(r[k] == v for k, v in scope.items())]
    if not rows:
        raise HTTPException(404, "No verified observation for this scope and period.")
    return rows


@app.get("/api/comparison", response_model=Difference, response_model_exclude_unset=True)
def comparison(q: Annotated[Comparison, Query()]):
    """Change exactly one dimension. Compare against BE or an earlier FY first."""
    facts = analytics.financial_facts()
    base = facts[q.state, q.fy, q.sector, q.stage]
    current = facts[q.compare_state or q.state, q.compare_fy or q.fy, q.sector, q.compare_stage or q.stage]
    try:
        return analytics.compare(base, current)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/query", response_model=Answer, response_model_exclude_unset=True)
def query(body: Question):
    """Answer a single question. Unsupported claims return an abstention."""
    event("query", planner=body.gemini_planner, verify=body.verify_evidence,
          select=body.gemini, follow_up=body.follow_up is not None)
    allow_generation(body.gemini or body.gemini_planner or body.verify_evidence)
    if body.gemini and body.verify_evidence:
        raise HTTPException(422, "Choose one passage selection method.")
    if "follow_up" in body.model_fields_set:
        local = resolve(body.question, body.follow_up, assistant, semantic=body.gemini_planner)
        if local:
            event("conversation", route=local["route"])
            return local
    if body.verify_evidence:
        ask = assistant.planned_answer if body.gemini_planner else assistant.answer
        return ask(body.question, verify_evidence=True)
    if body.gemini_planner:
        return assistant.planned_answer(body.question, gemini=body.gemini)
    return assistant.answer(body.question, gemini=body.gemini)


@app.get("/api/planning-evidence")
def planning_evidence(scope: Annotated[PlanningScope, Query()]):
    """Preview the same local series and sector background used for contextual proposals."""
    observations = [r for r in analytics.indicators().values()
                    if r["state"] == scope.state and r["sector"] == scope.sector]
    return planning.context(scope.state, scope.sector, observations, assistant=assistant)


@app.post("/api/okrs", response_model=ProposedOKR, response_model_exclude_unset=True)
def proposals(body: Proposal):
    """Generate a review-only proposal. Improvement is relative percent."""
    allow_generation(body.gemini)
    try:
        return okrs.propose(**body.model_dump(), assistant=assistant)
    except okrs.ProposalInputError as exc:
        raise HTTPException(422, str(exc)) from exc
