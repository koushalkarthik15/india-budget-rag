"""Paired offline and opt-in live checks for undated policy discovery."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from budget_intelligence.answers import Assistant
from budget_intelligence.diagnostics import request_trace
from budget_intelligence.editions import SNAPSHOT, load
from budget_intelligence.retrieval import Plan
from .narrative_evaluation import citation_matches


def matches(result, targets, anchor):
    if not targets:
        return result["route"] == "abstain" and not result["citations"]
    return result["route"] == "retrieve" and any(
        citation_matches(result, row)
        and result["citations"][0].get("edition") == row["edition"]
        and result["citations"][0].get("claim_period") is None
        and result["answer"] in row["text"]
        and anchor.casefold() in result["answer"].casefold()
        for row in targets)


def outcome(result):
    """Distinguish the decision path from whether the expected route matched."""
    planning = result.get("planning", {})
    verification = result.get("verification_status")
    if planning.get("fallback_used"):
        return "planner_unavailable"
    if planning.get("status") == "invalid_plan":
        return "invalid_plan"
    if verification and verification not in {"selected", "unsupported", "blocked", "no_candidates"}:
        return "verifier_unavailable"
    if verification:
        return verification
    if (planning.get("plan") or {}).get("intent") == "unsupported":
        return "planner_refusal"
    if result["route"] == "clarify":
        return "clarify"
    return "local" if not planning else planning["status"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Send questions and eligible passages to Gemini")
    parser.add_argument("--holdout", action="store_true", help="Use the separate paraphrase set")
    parser.add_argument("--ranks", action="store_true", help="Measure known-scope ranks locally only")
    args = parser.parse_args()
    if args.ranks and args.live:
        parser.error("Rank diagnostics are offline only")
    name = "discovery_holdout.csv" if args.holdout else "discovery_cases.csv"
    with Path(__file__).with_name(name).open(encoding="utf-8", newline="") as f:
        cases = list(csv.DictReader(f))
    index = load()
    if not cases or len({c["question"] for c in cases}) != len(cases):
        raise ValueError("Empty or duplicate cases")
    for case in cases:
        targets = [index.rows[key] for key in case["aliases"].split("|") if key]
        anchor = case["anchor"].casefold()
        if bool(targets) != bool(anchor) or any(anchor not in r["text"].casefold() for r in targets):
            raise ValueError(case["question"])
        case["targets"] = targets
    app = Assistant("chroma", expanded=True)
    if args.ranks:
        counts = Counter()
        for case in cases:
            if not case["targets"]:
                continue
            row = case["targets"][0]
            scope = Plan("retrieve", row["state"], row["sector"], kind="description", basis="discovery")
            hits = app.search(case["question"], scope)
            counts["positive"] += 1
            for k in (3, 5):
                counts[f"hits_at_{k}"] += any(r in case["targets"] for r in hits[:k])
                counts[f"passages_at_{k}"] += len(hits[:k])
        print(json.dumps(dict(dataset=name, counts=counts)))
        return
    for mode in (["offline", "live"] if args.live else ["offline"]):
        counts = Counter()
        for case in cases:
            q = case["question"]
            start = perf_counter()
            with request_trace() as request_id:
                result = app.planned_answer(q, verify_evidence=True) if mode == "live" else app.answer(q)
            decision = outcome(result)
            passed = matches(result, case["targets"], case["anchor"])
            group = "positive" if case["targets"] else "negative"
            counts[group] += 1
            counts[group + "_passed"] += int(passed)
            counts[group + "_" + decision] += 1
            print(json.dumps(dict(mode=mode, request_id=request_id, decision=decision,
                                  question=q, expected=case["aliases"], passed=passed,
                                  seconds=round(perf_counter()-start, 3), result=result)), flush=True)
        print(json.dumps(dict(mode=mode, snapshot=SNAPSHOT, counts=counts)), flush=True)


if __name__ == "__main__":
    main()
