"""Score validated interpretations independently using the same end-to-end requests."""
from time import perf_counter

from budget_intelligence.query_planner import QueryPlan

INTENTS = dict(sql="financial", indicator="indicator", retrieve="narrative",
               compare="comparison", clarify="clarify", abstain="unsupported")


def exact_parameters(case, plan, refs):
    target = case["target"]
    if plan.intent == "unsupported":
        return True  # Refusal reason is reviewed separately.
    if plan.intent == "clarify":
        return plan.missing_fields == [target]
    if plan.intent == "narrative":
        row = refs["retrieve"][target]
        kind = "listing" if row["listing_only"] else "audit" if row["role"] == "audit" else "description"
        return (plan.state, plan.sector, plan.year, plan.kind) == (
            row["state"], row["sector"], row["document_fy"], kind)
    return set(plan.keys()) == {tuple(key.split()) for key in target.split(";")}


class PlannerMetrics:
    def __init__(self):
        self.elapsed = 0
        self.fallbacks = self.calls = self.intents = self.exact = self.rejected = 0
        self.total = self.unsupported = self.clarified = self.ambiguous = 0
        self.failures = []
        self.adjusted = self.retries = self.unadjusted_exact = 0

    def measure(self, ask, case, refs):
        start = perf_counter()
        result = ask(case["question"])
        self.elapsed += perf_counter() - start
        info = result["planning"]
        self.total += 1
        attempts = info["attempts"]
        self.calls += attempts
        self.retries += max(0, attempts - 1)
        self.adjusted += bool(info.get("adjusted_fields"))
        self.fallbacks += info["fallback_used"]
        plan = QueryPlan.model_validate(info["plan"]) if info["plan"] else None
        correct = plan is not None and plan.intent == INTENTS[case["intent"]]
        exact = correct and exact_parameters(case, plan, refs)
        self.intents += correct
        self.exact += exact
        self.unadjusted_exact += exact and not info.get("adjusted_fields")
        if case["intent"] == "abstain":
            self.unsupported += 1
            self.rejected += correct
        if case["intent"] == "clarify":
            self.ambiguous += 1
            self.clarified += exact
        if not exact:
            self.failures.append(dict(**case, planning=info))
        return result

    def report(self):
        passed = (100 * self.intents >= 90 * self.total and 100 * self.exact >= 85 * self.total
                  and self.rejected == self.unsupported and 100 * self.clarified >= 80 * self.ambiguous)
        return dict(passed=passed, total=self.total, correct_intents=self.intents,
                    exact=self.exact, rejected=self.rejected, unsupported=self.unsupported,
                    clarified=self.clarified, ambiguous=self.ambiguous, fallbacks=self.fallbacks,
                    adjusted=self.adjusted, unadjusted_exact=self.unadjusted_exact,
                    retries=self.retries, planner_requests=self.calls,
                    mean_end_to_end_ms=round(1000 * self.elapsed / self.total),
                    failures=self.failures)
