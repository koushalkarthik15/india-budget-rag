"""Generate review-only, statewide OKR proposals from verified outcome observations."""
import argparse
import json
import re
from decimal import Decimal, ROUND_HALF_UP

from .analytics import indicators

STATES = {"AP": "Andhra Pradesh", "TS": "Telangana"}
OBJECTIVES = {
    "health": "Improve infant survival",
    "education": "Improve secondary school retention",
    "agriculture": "Improve rice productivity",
}
ACTIONS = {
    "health": [
        "Review infant mortality reporting with district health teams.",
        "Pilot follow-up reminders for newborn care visits.",
        "Review referral pathways for newborn care in remote areas.",
    ],
    "education": [
        "Review how schools record transfers and dropouts.",
        "Pilot attendance follow-up with families of secondary students.",
        "Review barriers to returning to school after prolonged absence.",
    ],
    "agriculture": [
        "Check rice yield estimates against comparable crop-area records.",
        "Pilot field demonstrations with rice growers.",
        "Review access to extension advice across rice-growing districts.",
    ],
}
FOCUS = ("measurement", "outreach", "access")


class ProposalInputError(ValueError):
    """Invalid planning inputs that can be explained to an API caller."""


def period_start(period, kind):
    if not re.fullmatch(r"[1-9][0-9]{3}", period[:4]):
        raise ProposalInputError("Expected a four-digit year")
    start = int(period[:4])
    expected = str(start) if kind == "calendar" else f"{start}-{(start + 1) % 100:02d}"
    if period != expected:
        raise ProposalInputError(f"Invalid {kind} year. Expected a label like {expected}")
    return start


def scenario(row, improvement):
    if improvement is None:
        return None
    raw = str(improvement)
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,4})?", raw):
        raise ProposalInputError("Supply a relative percentage with up to four decimal places")
    change = Decimal(raw)
    if not 0 < change <= 100:
        raise ProposalInputError("Relative improvement must be above zero and at most 100 percent")
    baseline = Decimal(row["value"])
    sign = -1 if row["direction"] == "lower" else 1
    target = (baseline * (1 + sign * change / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if target == baseline:
        raise ProposalInputError("Improvement is too small at two decimal places")
    return str(target)


def action(sector, focus, use_gemini):
    options = ACTIONS[sector]
    fallback = options[FOCUS.index(focus)]
    if not use_gemini:
        return fallback, "template"
    from .gemini import request_json
    status, output = request_json(
        "Choose the proposed action best suited to the objective and planning focus. "
        "Return its zero-based index only in the action field.",
        {"type": "object", "properties": {"action": {"type": "integer"}}, "required": ["action"]},
        dict(objective=OBJECTIVES[sector], focus=focus, options=options))
    if status != "ok":
        return fallback, "template_fallback_" + status
    choice = output.get("action")
    if set(output) != {"action"} or type(choice) is not int or not 0 <= choice < len(options):
        return fallback, "template_fallback_invalid_selection"
    return options[choice], "gemini_selection"


def propose(state, sector, target_period, *, baseline_period=None, improvement=None,
            focus="measurement", gemini=False, contextual=False, assistant=None):
    if state not in STATES or sector not in OBJECTIVES or focus not in FOCUS:
        raise ProposalInputError("Unsupported state, sector or planning focus")
    rows = [r for r in indicators().values() if r["state"] == state and r["sector"] == sector]
    if not rows or len({(r["metric"], r["period_type"], r["unit"], r["direction"]) for r in rows}) != 1:
        raise ValueError("A single comparable indicator series is required")
    latest = max(rows, key=lambda r: r["period"])
    baseline = latest if baseline_period is None else next(
        (r for r in rows if r["period"] == baseline_period), None)
    if baseline is None or baseline["direction"] not in ("lower", "higher"):
        raise ProposalInputError("No verified baseline with that period and direction")
    kind = baseline["period_type"]
    if period_start(target_period, kind) <= period_start(latest["period"], kind):
        raise ProposalInputError("Proposed period must follow the available observations")
    target = scenario(baseline, improvement)
    lower = baseline["direction"] == "lower"
    metric = {"health": "infant mortality rate", "education": "secondary school dropout rate",
              "agriculture": "rice yield"}[sector]
    unit = baseline["unit"].replace("_", " ").replace("1000", "1,000")
    threshold = ("to at most" if lower else "to at least") if target else ("below" if lower else "above")
    verb = "Reduce" if lower else "Raise"
    result = (f"{verb} the statewide {metric} {threshold} {target or baseline['value']} {unit} "
              f"in {kind} year {target_period}.")
    initiative, method = action(sector, focus, gemini and not contextual)
    proposal = {
        "status": "PROPOSAL - human review required",
        "state": state, "sector": sector,
        "objective": f"{OBJECTIVES[sector]} in {STATES[state]}.",
        "proposed_owner": f"{STATES[state]} state {sector} programme lead",
        "key_result": result, "baseline": baseline,
        "proposed_target": {"period_type": kind, "period": target_period, "unit": baseline["unit"],
                            "value": target, "relative_improvement_percent": str(improvement) if target else None,
                            "basis": "user scenario" if target else "numeric target pending approval"},
        "measurement": f"Compare the same statewide {metric} series and unit against {kind} year {baseline['period']}.",
        "proposed_action": initiative, "action_method": method, "focus": focus,
        "limitation": "Historical baseline. Verify current conditions and feasibility before adoption. "
                      "No official commitment, achievement or causal effect is established.",
    }
    if contextual:
        from .planning import context, draft
        evidence = context(state, sector, rows, assistant=assistant)
        proposal["planning_evidence"] = evidence
        if gemini:
            draft(proposal, evidence, OBJECTIVES[sector])
    return proposal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", choices=STATES)
    parser.add_argument("sector", choices=OBJECTIVES)
    parser.add_argument("target_period")
    parser.add_argument("--baseline-period")
    parser.add_argument("--improvement", help="Proposed relative change in percent, not percentage points")
    parser.add_argument("--focus", choices=FOCUS, default="measurement")
    parser.add_argument("--contextual", action="store_true",
                        help="Attach trends and policy context. With --gemini share qualitative changes and a passage.")
    parser.add_argument("--gemini", action="store_true",
                        help="Select an action or, with --contextual, draft an objective and two actions")
    args = parser.parse_args()
    try:
        print(json.dumps(propose(**vars(args)), indent=2))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
