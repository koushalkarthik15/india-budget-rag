"""Offline, citation-bound answers. Reject unfamiliar topics before presenting a passage."""
import argparse
import json
import logging
import re
from time import perf_counter

from . import analytics
from .diagnostics import event, trace_answer
from .retrieval import (CONTRACT, LexicalIndex, Plan, discovery_plan, eligible, normalize,
                        plan, policy_text, publication_plan, tokens)

REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
DEFAULT_METHOD = "chroma"
METHODS = ("chroma", "semantic", "bm25")
SCOPE_WORDS = set("""health education agriculture school government document speech budget
    policy objective strategy goal priority priorities description audit guidance programme
    demand listing page physical subhead listed list nhm""".split())
QUESTION_WORDS = set("""describe described explain explanation highlight appear appeared
    propose proposed suggest suggested say said discuss stated state include included
    regarding mention mentioned intended use meant does want could would help get advice be
    according provide approach change whose designed unknown missing information there
    financial support link between""".split())
# General vocabulary bridges only. Each substitute must occur in the scoped evidence.
RELATED = {
    "farming": {"farmer", "agriculture"}, "farmer": {"farm", "farming"},
    "clothing": {"uniform"}, "supplies": {"textbook", "notebook"},
    "community": {"section"}, "communities": {"section"},
    "reduce": {"reduction"}, "aim": {"reduction"}, "measure": {"rate"},
    "subsidised": {"subsidy"}, "machine": {"machinery"}, "buy": {"procure"},
    "capacity": {"capacities"}, "building": {"scale", "buildings"},
    "training": {"course"}, "location": {"established"}, "named": {"known"},
    "language": {"medium"}, "introduced": {"introduce"}, "protect": {"security"},
    "infrastructure": {"facilities", "building"}, "improvement": {"repair"},
    "body": {"authority"}, "fall": {"decrease"},
}


def concept_terms(text):
    """Normalize equivalent expressions on both sides, retaining unknown qualifiers."""
    text = policy_text(normalize(text))
    for pattern, replacement in (
        (r"no[- ]premium|free of charge", "free"),
        (r"crop cover", "crop insurance"),
        (r"dropping out|drop out", "dropout"),
        (r"fees", "fee"),
        (r"subsidised|subsidized|subsidies", "subsidy"),
        (r"hire|hiring", "hire"),
        (r"machines?", "machinery"),
        (r"labou?r rooms?|delivery rooms?", "delivery room"),
        (r"improving|improvement", "improve"),
        (r"health services?", "service"),
        (r"children", "child"),
        (r"fatalities|fatality", "death"),
        (r"reviewing|review|analysis|analysing|analyzing", "review"),
        (r"responsible for|nodal agency", "responsibility"),
        (r"running|handles|implementation", "administer"),
    ):
        text = re.sub(rf"\b(?:{pattern})\b", replacement, text)
    return set(tokens(text))


def discovery_supported(question, row):
    """Require topic words in the passage itself before optional sentence selection."""
    from .evidence_verification import permitted
    if not permitted(question, row):
        return False
    text = normalize(question).replace("’s", "").replace("'s", "")
    text = re.sub(r"\bimr\b", "infant mortality", text)
    text = re.sub(r"\b(reducing|lowering|cutting|lower|cut)\b", "reduce", text)
    concepts = concept_terms(text)
    terms = concepts - set("""
        tg has have are doing initiative programme scheme policies measure government state
        addressing address tackle tackling describe described tell me support
        intend propose need want learn among can
    """.split())
    evidence = concept_terms(row["text"])
    if {"fee", "support"} <= concepts:
        if "reimbursement" not in evidence:
            return False
        terms.difference_update({"trying", "through"})
    if {"hire", "machinery", "farm"} <= evidence and {"hire", "machinery"} <= terms:
        terms.discard("farmer")
    if "dropout" in terms:
        terms.discard("school")
        if terms.intersection({"discourage", "prevent"}):
            terms.difference_update({"discourage", "prevent"})
            terms.add("reduce")
    if "reduce" in terms:
        if not evidence.intersection({"reduce", "lower", "reduction", "reducing"}):
            return False
        terms.remove("reduce")
    # A generic action alone does not identify the subject of a description.
    return bool(terms - {"review", "improve", "administer", "responsibility"}) and terms <= evidence


def supported(question, row):
    """Conservative vocabulary check, never a proof of entailment."""
    from .evidence_verification import permitted
    if not permitted(question, row):
        return False
    text = normalize(question)
    if row.get("edition"):
        text = re.sub(r"\b(?:socio[ -]economic )?(?:outlook|survey)\b", "", text)
        text = text.replace(row["edition"], "")
    text = re.sub(r"\b(?:were|was) to receive\b", "intended", text)
    if re.search(r"\b(how many|how much|when|why did .*achieve|cost|paid|rupees|percent|"
                 r"million|lakh|beneficiaries|causal|effect|success|completed|current|today)\b|[\u20b9%]", text):
        return False
    if row["listing_only"] and not re.match(r"(?:what|which)\b", text):
        return False
    if re.search(r"\b(?:why|reason|explain)\b", text) and row["listing_only"]:
        return False
    if text.startswith("why ") and row["role"] != "audit" and "because" not in row["text"].lower():
        return False
    text = re.sub(r"\b20\d\d[-\u2013/]\d\d\b", "", text)
    for page in re.findall(r"\bphysical page (\d+)\b", text):
        if int(page) != row["physical_page"]:
            return False
    text = re.sub(r"\bphysical page \d+\b", "", text)
    evidence = set(tokens(" ".join([*row["context"], row["text"]])))
    terms = set(tokens(text)) - QUESTION_WORDS - SCOPE_WORDS
    if any(t.isdigit() for t in terms) and not row["listing_only"]:
        return False
    return bool(terms) and all(t in evidence or RELATED.get(t, set()) & evidence for t in terms)


def abstain(reason):
    return dict(route="abstain", answer=reason, citations=[])


def structured(question, route):
    try:
        row = analytics.answer(question)
    except analytics.UnsupportedLookup:
        return abstain("Unable to verify this exact scope, stage or observation period.")
    return format_record(row, route)


def format_record(row, route):
    if route == "sql":
        follow_up = dict(state=row["state"], year=row["fy"], stage=row["stage"],
                         sector=row["sector"].split("_")[0])
        group = {"education_group": "education including sports, art and culture",
                 "health_family": "health and family welfare",
                 "agriculture_allied": "agriculture and allied activities"}[row["sector"]]
        statement = (f"{row['state']} FY {row['fy']} {group} ({row['stage']}, excluding loans) "
                     f"was INR {row['crore']} crore.")
    else:
        follow_up = dict(state=row["state"], metric=row["metric"], year=row["period"])
        statement = (f"{row['state']} {row['metric'].replace('_', ' ')} in {row['period_type']} "
                     f"year {row['period']} was {row['value']} {row['unit'].replace('_', ' ')}. "
                     "Official achievement is unknown.")
    scope = dict(state=row["state"], sector=row["sector"].split("_")[0])
    if route == "indicator":
        scope["baseline_period"] = row["period"]
    return dict(route=route, answer=statement, citations=row["citations"], follow_up=follow_up,
                planning_scopes=[scope])


class Assistant:
    def __init__(self, method=DEFAULT_METHOD, *, gemini=False, expanded=False):
        if method not in METHODS:
            raise ValueError("Unknown retrieval method")
        self.gemini = gemini
        self.method = method
        self.expanded = expanded
        self.index = None
        self.dense = None

    def search(self, question, scope):
        if self.index is None:
            if self.expanded:
                from .editions import load
                self.index = load()
            else:
                lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
                self.index = LexicalIndex.frozen(lock)
        if self.method == "bm25":
            related = concept_terms(question) - set(tokens(question)) if scope.basis == "discovery" else set()
            scores = self.index.scores(question + " " + " ".join(sorted(related)) if related else question)
            # Only expand empty lexical searches. Check the original question
            # against each candidate later, never the expanded search text.
            if not self.index.candidates(scope, scores):
                related = {word for term in tokens(question) for word in RELATED.get(term, ())}
                if related:
                    scores = self.index.scores(question + " " + " ".join(sorted(related)))
        else:
            from .semantic import SemanticIndex, local_encoder
            if self.dense is None:
                encoder, revision = local_encoder(REVISION)
                if self.method == "chroma":
                    from .chroma import ChromaIndex
                    if self.expanded:
                        from .editions import VECTOR_STORE
                        self.dense = ChromaIndex(self.index, encoder, revision, path=VECTOR_STORE)
                    else:
                        self.dense = ChromaIndex(self.index, encoder, revision)
                else:
                    self.dense = SemanticIndex(self.index, encoder)
            if self.method == "chroma":
                scores = self.dense.scores(question, scope)
                eligible = {r["canonical_alias"] for r in self.index.candidates(scope)}
                if set(scores) != eligible:
                    raise ValueError("Chroma candidates disagree with the frozen citation scope")
            else:
                scores = self.dense.scores(question)
        return self.index.candidates(scope, scores)

    @trace_answer
    def planned_answer(self, question, *, gemini=False, verify_evidence=False):
        if publication_plan(question) or discovery_plan(question):
            # Already scoped. Verification can assess the ranked passages directly.
            return self.answer(question, gemini=gemini, verify_evidence=verify_evidence)
        from .query_planner import create_query_plan
        start = perf_counter()
        status, query, diagnostics = create_query_plan(question)
        fallback = status in {"missing_key", "invalid_model", "request_failed"} or status.startswith("http_")
        event("planner", status=status, intent=query.intent if query else None,
              fallback=fallback, elapsed_ms=round((perf_counter() - start) * 1000, 1),
              **diagnostics)
        if fallback:
            result = self.answer(question, gemini=False)
            if result["route"] == "abstain":
                result["answer"] = ("Query planning was unavailable and local checks could not "
                                    "answer this question. Please try again later.")
        elif query is None:
            if diagnostics.get("reason") == "unknown_qualifier":
                result = abstain("The requested breakdown could not be verified. Try a state-level "
                                 "sector total or a supported indicator.")
            else:
                result = abstain("Unable to validate the interpretation. Please rephrase the question.")
        else:
            result = self.execute_plan(question, query, gemini, verify_evidence)
        result["planning"] = dict(status=status, fallback_used=fallback, **diagnostics,
                                  plan=query.model_dump(exclude_none=True) if query else None)
        return result

    def execute_plan(self, question, query, gemini, verify_evidence=False):
        from .query_planner import QUESTIONS, REASONS
        if query.intent == "unsupported":
            return abstain(REASONS[query.reason])
        if query.intent == "clarify":
            if query.state and query.missing_fields == ["year"]:
                from .conversation import clarification
                return clarification(query.model_dump(include={"state", "sector", "metric", "stage"},
                                                      exclude_none=True))
            return dict(route="clarify", missing_fields=query.missing_fields, citations=[],
                        answer=" ".join(QUESTIONS[field] for field in query.missing_fields))
        if query.intent == "discovery":
            scope = Plan("retrieve", query.state, query.sector, kind="description", basis="discovery")
            return self.narrative(question, scope, gemini, verify_evidence, discovery_query=query)
        if query.intent == "narrative":
            scope = Plan("retrieve", query.state, query.sector, query.year, query.kind)
            return self.narrative(question, scope, gemini, verify_evidence)
        indicator = query.intent == "indicator"
        records = analytics.indicators() if indicator else analytics.financial_facts()
        try:
            rows = [analytics.lookup(records, key) for key in query.keys()]
        except analytics.UnsupportedLookup:
            return abstain("No verified record for the requested scope.")
        if query.intent != "comparison":
            return format_record(rows[0], "indicator" if indicator else "sql")
        diff = analytics.compare(*rows)
        lines = [format_record(row, "sql")["answer"] for row in rows]
        percent = diff["change_percent"]
        if percent is not None:
            lines.append(f"Second relative to first: {percent:+.2f}%.")
        return dict(route="compare", answer="\n".join(lines),
                    planning_scopes=[dict(state=s, sector=query.sector)
                                     for s in dict.fromkeys(row["state"] for row in rows)],
                    citations=[citation for row in rows for citation in row["citations"]])

    @trace_answer
    def answer(self, question, *, gemini=None, verify_evidence=False):
        use_gemini = self.gemini if gemini is None else gemini
        scope = plan(question)
        event("local_route", route=scope.route, basis=scope.basis)
        if scope.route in ("sql", "indicator"):
            return structured(question, scope.route)
        if scope.route != "retrieve":
            return abstain("No supported single scope or evidence type for this request.")
        return self.narrative(question, scope, use_gemini, verify_evidence)

    def narrative(self, question, scope, use_gemini, verify_evidence=False, *, discovery_query=None):
        # The model phrase affects ranking only. Support always uses the user's words.
        topic = discovery_query.topic if discovery_query else None
        search_text = f"{question} {topic}" if topic else question
        start = perf_counter()
        hits = [r for r in self.search(search_text, scope) if eligible(r, scope)]
        discovery = scope.basis == "discovery"
        local_hits = ([r for r in hits if discovery_supported(question, r)] if discovery else hits)[:3]
        event("retrieval", method=self.method, expanded=self.expanded, basis=scope.basis,
              enriched=bool(topic), hits=len(hits), local_candidates=len(local_hits),
              elapsed_ms=round((perf_counter() - start) * 1000, 1))
        event("ranked_sources", level=logging.DEBUG, aliases=[r["alias"] for r in hits[:3]])
        row = None
        if verify_evidence:
            from .evidence_verification import verify
            # Preserve a locally supported lower-ranked match. Otherwise let the
            # verifier assess paraphrases without a second plan or search.
            candidates = hits[:3] if discovery_query is not None or not local_hits else local_hits
            start = perf_counter()
            status, row, extract = verify(question, scope, candidates)
            event("verification", status=status, candidates=len(candidates),
                  elapsed_ms=round((perf_counter() - start) * 1000, 1))
            if status in {"blocked", "unsupported", "no_candidates"}:
                return dict(abstain("No verified extract is available for this request."),
                            verification_status=status)
        if row is None:
            row = next((hit for hit in local_hits if discovery or supported(question, hit)), None)
        if row is None:
            event("no_support", candidates=len(local_hits))
            refusal = abstain("The approved passages do not establish the requested detail.")
            if verify_evidence:
                refusal["verification_status"] = status
                refusal["answer"] = ("Evidence verification was unavailable and local checks "
                                     "could not confirm an answer. Please try again later.")
            return refusal
        label = ("Listing only" if row["listing_only"] else
                 "Audit observation" if row["role"] == "audit" else
                 "Archived guidance" if row["archive_member"] else
                 "Budget speech" if row["family"] == "budget_speech" else "Budget description")
        citation = {k: row[k] for k in (
            "id", "alias", "state", "sector", "document_fy", "physical_page", "printed_page",
            "url", "source_sha256", "archive_member", "role", "listing_only")}
        if row["archive_member"]:
            citation["archive_sha256"] = row["archive_sha256"]
        result = dict(route="retrieve", label=label, context=row["context"], answer=row["text"],
                      planning_scopes=[dict(state=row["state"], sector=row["sector"])],
                      citations=[citation], limitation="Documentary evidence only. Delivery and achievement are unverified.")
        if row.get("edition"):
            citation.update({k: row[k] for k in ("title", "edition", "publication_year", "claim_period")})
            result["label"] = row["title"]
            result["limitation"] = ("The edition identifies the source only. No in-scope activity period, "
                                    "delivery or achievement is established.")
        normalized = normalize(question)
        if policy_text(normalized) != normalized:
            result["limitation"] += " The source does not specify which tuition expenses are covered."
        if verify_evidence:
            result["verification_status"] = status
            if extract:
                result.update(passage=row["text"], answer=extract)
        elif use_gemini:
            from .gemini import select
            status, selection = select(question, row)
            event("selection", status=status)
            if status == "unsupported":
                return abstain("Gemini found no supported answer in the approved passage.")
            result["gemini_status"] = status
            if selection:
                result["passage"] = row["text"]
                result["answer"] = selection
        event("cited_source", level=logging.DEBUG, alias=row["alias"])
        return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--method", choices=METHODS, default=DEFAULT_METHOD)
    parser.add_argument("--gemini-planner", action="store_true",
                        help="Send each question to Gemini for intent extraction")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--verify-evidence", action="store_true",
                           help="Share the question and up to three passages with Gemini")
    selection.add_argument("--gemini", action="store_true",
                        help="Send supported narrative questions and passage content to Gemini")
    parser.add_argument("--expanded", action="store_true", help="Use the reviewed publication snapshot")
    args = parser.parse_args()
    assistant = Assistant(args.method, gemini=args.gemini, expanded=args.expanded)
    for question in args.questions:
        ask = assistant.planned_answer if args.gemini_planner else assistant.answer
        result = ask(question, gemini=args.gemini, verify_evidence=args.verify_evidence)
        print(json.dumps(dict(question=question, **result), indent=2))


if __name__ == "__main__":
    main()
