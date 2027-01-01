"""Resolve short structured follow-ups without storing history or forwarding it to a model."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from .analytics import YEARS
from .answers import abstain
from .query_planner import QUESTIONS, QueryPlan, Stage, State, question_text

STATES = {"ap": "AP", "andhra pradesh": "AP", "ts": "TS", "tg": "TS", "telangana": "TS"}
STAGES = {"actual": "actual", "actual expenditure": "actual", "be": "BE", "budget estimate": "BE",
          "re": "RE", "revised estimate": "RE"}
SECTORS = ("health", "education", "agriculture")
CALENDAR = tuple(year[:4] for year in YEARS)


class FollowUp(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    state: State | None = None
    year: str | None = None
    sector: Literal["health", "education", "agriculture"] | None = None
    stage: Stage | None = None
    metric: Literal["rice_yield", "secondary_dropout", "infant_mortality"] | None = None

    @model_validator(mode="after")
    def check_scope(self):
        periods = CALENDAR if self.metric == "infant_mortality" else YEARS
        if self.year is not None and self.year not in periods:
            raise ValueError("Unsupported reporting period")
        if self.metric and (self.sector or self.stage):
            raise ValueError("Indicator context cannot include financial filters")
        if not self.metric and not self.sector:
            raise ValueError("Missing subject")
        return self


def clarification(fields):
    missing = [k for k in ("state", "year", "stage") if k not in fields
               and not (k == "stage" and "metric" in fields)]
    return dict(route="clarify", missing_fields=missing, follow_up=fields, citations=[],
                answer=" ".join(QUESTIONS[k] for k in missing))


def incomplete_question(text):
    # Keep scheme, district and other qualifiers out of aggregate follow-ups.
    state = "|".join(STATES)
    sector = "|".join(SECTORS)
    spend = re.fullmatch(rf"how much did ({state}) spend on ({sector})", text)
    if spend:
        return clarification(dict(state=STATES[spend[1]], sector=spend[2], stage="actual"))
    budget = re.fullmatch(rf"what was (?:the )?({sector}) budget (?:of|for) ({state}) in (?:fy )?(\d{{4}}-\d\d)", text)
    if budget and budget[3] in YEARS:
        return clarification(dict(state=STATES[budget[2]], sector=budget[1], year=budget[3]))
    indicator = re.fullmatch(r"what was (?:the )?(rice yield|secondary dropout) in (crop|school) year (\d{4}-\d\d)", text)
    if indicator and indicator[3] in YEARS and (indicator[1], indicator[2]) in {
            ("rice yield", "crop"), ("secondary dropout", "school")}:
        return clarification(dict(metric=indicator[1].replace(" ", "_"), year=indicator[3]))
    return None


def resolve(question, previous, assistant):
    text = question_text(question).strip(" .?!")
    if previous is None:
        return incomplete_question(text)
    if (previous.state and previous.year and previous.metric == "infant_mortality"
            and re.fullmatch(r"(what|which) (initiatives|programmes|schemes) "
                             r"(has the government (introduced|described) to address this|address this)", text)):
        # Carry the topic, never reinterpret an observation year as an edition.
        result = assistant.answer(f"What initiatives address infant mortality in {previous.state}?",
                                  gemini=False)
        if result["route"] == "retrieve":
            result["limitation"] = ("This is a description, not evidence of introduction in "
                                    f"{previous.year}. " + result["limitation"])
        return result
    comparison = re.fullmatch(r"compare(?: that| it| this)? (?:with|to|against) (.+)", text)
    value = comparison[1] if comparison else re.sub(r"^(?:what about|how about|and|for|in) ", "", text)
    fields = previous.model_dump(exclude_none=True)
    if value in STATES:
        key, new = "state", STATES[value]
    elif value in SECTORS and not previous.metric:
        key, new = "sector", value
    elif value in STAGES and not previous.metric:
        key, new = "stage", STAGES[value]
    elif re.fullmatch(r"(?:fy )?\d{4}(?:-\d\d)?", value):
        key, new = "year", value.removeprefix("fy ")
        periods = CALENDAR if previous.metric == "infant_mortality" else YEARS
        if new not in periods or (previous.metric and value.startswith("fy ")):
            return abstain("That year is outside the available reporting periods for this measure.")
    else:
        # A complete new question goes through normal routing with no inherited slots.
        return incomplete_question(text)

    if comparison:
        if (previous.metric or key == "sector" or not all((previous.state, previous.stage, previous.year))
                or fields[key] == new):
            return abstain("Compare two distinct states, financial years or stages within one spending group.")
        if key == "stage" and "BE" not in (previous.stage, new):
            return abstain("Stage comparisons require a budget estimate as the baseline.")
        if (key == "year" and new < previous.year) or (key == "stage" and new == "BE"):
            fields[key], new = new, fields[key]
        fields["compare_" + key] = new
        intent = "comparison"
    else:
        fields[key] = new
        pending = clarification(fields)
        if pending["missing_fields"]:
            return pending
        intent = "indicator" if previous.metric else "financial"

    # All values come from validated enums and supported periods, never from prior amounts.
    query = QueryPlan(intent=intent, **fields)
    return assistant.execute_plan(question, query, False)
