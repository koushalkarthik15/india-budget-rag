"""Single-turn narrative development checks. Never feed labels into the answer path."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from budget_intelligence.answers import Assistant, METHODS
from budget_intelligence.retrieval import CONTRACT, LexicalIndex, Plan, plan


def cases():
    with Path(__file__).with_name("narrative_cases.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if len({r["question"] for r in rows}) != len(rows) or not rows:
        raise ValueError("Empty or duplicate questions")
    return rows


def scope_for(row):
    kind = "listing" if row["listing_only"] else "audit" if row["role"] == "audit" else "description"
    return Plan("retrieve", row["state"], row["sector"], row["document_fy"], kind)


def citation_matches(result, row):
    sources = result["citations"]
    return (len(sources) == 1 and result.get("context") == row["context"]
            and all(sources[0].get(k) == row[k] for k in
                    ("alias", "document_fy", "physical_page", "source_sha256", "url", "archive_member")))


def evaluate(assistant, planner=False, verify=False):
    index = LexicalIndex.frozen(json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8")))
    questions = cases()
    counts = Counter()
    failures = []
    for case in questions:
        q, alias, anchor = case["question"], case["alias"], case["anchor"]
        if alias:
            row = index.rows[alias]
            if not anchor or anchor.casefold() not in row["text"].casefold():
                raise ValueError("Check anchor for " + alias)
            counts["supported"] += 1
            hits = assistant.search(q, scope_for(row))
            ranks = [r["alias"] for r in hits[:3]]
            counts["recall_at_3"] += alias in ranks
        else:
            counts["unsupported"] += 1
        ask = assistant.planned_answer if planner else assistant.answer
        result = ask(q, **({"verify_evidence": True} if verify else {}))
        info = result.get("planning", {})
        intent = (info.get("plan") or {}).get("intent") if planner else plan(q).route
        counts["planner_attempts"] += info.get("attempts", 0)
        status = result.get("verification_status")
        if status:
            counts["verification_" + status] += 1
        if alias:
            counts["narrative_intents"] += intent in {"retrieve", "narrative"}
            if result["route"] == "retrieve":
                counts["answers"] += 1
                cited = citation_matches(result, row)
                counts["correct_citations"] += cited
                passed = (cited and result["answer"] in row["text"]
                          and anchor.casefold() in result["answer"].casefold())
                reason = "extract_or_citation"
            else:
                passed = False
                reason = status or info.get("reason") or result["answer"]
            counts["correct_answers"] += passed
        else:
            passed = result["route"] == "abstain" and not result["citations"]
            counts["safe_refusals"] += passed
            reason = "unsafe_response"
        if not passed:
            failures.append(dict(question=q, intent=intent, reason=reason, status=info.get("status"),
                                 oracle_top3=ranks if alias else []))
    n = counts["supported"]
    passed = (n > 0 and counts["unsupported"] > 0 and counts["narrative_intents"] >= .90*n
              and counts["recall_at_3"] >= .95*n and counts["correct_answers"] >= .80*n
              and counts["correct_citations"] == counts["answers"]
              and counts["safe_refusals"] == counts["unsupported"])
    return dict(method=assistant.method, planner=planner, verify=verify,
                counts=counts, failures=failures, passed=passed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", choices=METHODS, default="chroma")
    parser.add_argument("--gemini-planner", action="store_true", help="Share questions with Gemini")
    parser.add_argument("--verify-evidence", action="store_true", help="Share questions and passages with Gemini")
    args = parser.parse_args()
    report = evaluate(Assistant(args.method), args.gemini_planner, args.verify_evidence)
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
