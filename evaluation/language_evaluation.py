"""Score single-turn budget questions against frozen evidence, without generation."""
import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen

from budget_intelligence import analytics
from budget_intelligence.answers import Assistant, METHODS
from budget_intelligence.retrieval import CONTRACT, LexicalIndex

CASES = Path(__file__).with_name("language_cases.csv")
TARGETS = dict(sql=90, indicator=90, retrieve=75, compare=75, clarify=80, abstain=100)


def cases():
    with CASES.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    questions = {row["question"].strip().casefold() for row in rows}
    if (len(questions) != len(rows) or "" in questions
            or {row["intent"] for row in rows} != set(TARGETS)
            or any(None in row or not row["target"] for row in rows)):
        raise ValueError("Invalid or duplicate evaluation cases")
    return rows


def references():
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    return dict(sql=analytics.financial_facts(), indicator=analytics.indicators(),
                retrieve=LexicalIndex.frozen(lock).rows)


def same_sources(actual, expected, keys):
    def signatures(rows):
        return Counter(tuple(str(row[k]) for k in keys) for row in rows)
    try:
        return bool(expected) and signatures(actual) == signatures(expected)
    except (TypeError, KeyError):
        return False


def grade(case, result, refs):
    intent, target = case["intent"], case["target"]
    if result.get("route") != intent:
        return "route"
    answer, sources = result.get("answer", ""), result.get("citations")
    if not answer.strip() or not isinstance(sources, list):
        return "response"
    if intent in ("abstain", "clarify"):
        if sources:
            return "unexpected citations"
        if intent == "clarify" and target not in result.get("missing_fields", []):
            return "missing field"
        return None
    if intent == "retrieve":
        row = refs["retrieve"][target]
        if answer != row["text"] or result.get("context") != row["context"]:
            return "passage"
        expected = [row]
        keys = ("alias", "document_fy", "physical_page", "source_sha256", "url")
    else:
        indicator = intent == "indicator"
        table = refs["indicator" if indicator else "sql"]
        records = [table[tuple(key.split())] for key in target.split(";")]
        expected = [c for row in records for c in row["citations"]]
        keys = ("id", "page", "url", "sha256") if indicator else ("file_id", "sheet", "cell", "url")
        lines = answer.splitlines() if intent == "compare" else [answer]
        for row in records:
            value = row["value"] if indicator else row["crore"]
            unit = row["unit"].replace("_", " ") if indicator else "crore"
            period = row["period"] if indicator else row["fy"]
            label = row["metric"].replace("_", " ") if indicator else row["stage"]
            required = [row["state"], period, label]
            if indicator:
                required.append(row["period_type"])
            else:
                required.append(row["sector"].split("_")[0])
            scoped = [line for line in lines if all(
                re.search(rf"\b{re.escape(word)}\b", line, re.I) for word in required)]
            if not scoped:
                return "scope"
            pattern = rf"(?<![\d.+-]){re.escape(value)}\s+{unit}\b"
            if not any(re.search(pattern, line, re.I) for line in scoped):
                return "value or unit"
    if not same_sources(sources, expected, keys):
        return "citations"
    return None


def evaluate(ask, metrics=None):
    refs = references()
    groups = {name: dict(passed=0, total=0, minimum_percent=goal)
              for name, goal in TARGETS.items()}
    failures = []
    for case in cases():
        result = metrics.measure(ask, case, refs) if metrics else ask(case["question"])
        reason = grade(case, result, refs)
        counts = groups[case["intent"]]
        counts["total"] += 1
        if reason:
            failures.append(dict(**case, actual=result.get("route"), reason=reason))
        else:
            counts["passed"] += 1
    for group in groups.values():
        group["met"] = group["passed"] * 100 >= group["total"] * group["minimum_percent"]
    return dict(groups=groups, failures=failures, passed=all(g["met"] for g in groups.values()))


def local_query(question, *, planner=False):
    request = Request("http://127.0.0.1:8000/api/query",
                      json.dumps(dict(question=question, gemini=False, gemini_planner=planner)).encode(),
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=90) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gemini-planner", action="store_true",
                        help="Send all questions to Gemini, with one retry per question on HTTP 429")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--http", action="store_true")
    mode.add_argument("--method", choices=METHODS, default="bm25")
    args = parser.parse_args()
    metrics = None
    if args.gemini_planner:
        from .planner_evaluation import PlannerMetrics
        metrics = PlannerMetrics()
    if args.http:
        def ask(question):
            return local_query(question, planner=args.gemini_planner)
    else:
        assistant = Assistant(args.method)
        ask = assistant.planned_answer if metrics else assistant.answer
    report = evaluate(ask, metrics)
    if metrics:
        report["planner"] = metrics.report()
        report["passed"] &= report["planner"]["passed"]
    print(json.dumps(dict(mode="http" if args.http else args.method, **report), indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
