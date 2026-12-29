"""Check exact evidence selection and abstention. This does not grade free-form prose."""
import argparse
import csv
import io
import json
from pathlib import Path

from budget_intelligence.answers import DEFAULT_METHOD, METHODS, Assistant
from budget_intelligence.retrieval import CONTRACT, verified_text
from .challenge import DIGEST


def check(assistant, rows):
    details = []
    for row in rows:
        result = assistant.answer(row["question"])
        expected = row.get("route", "retrieve" if row["alias"] else "abstain")
        passed = result["route"] == expected
        if passed and expected == "retrieve":
            passage = assistant.index.rows[row["alias"]]
            citation, = result["citations"]
            passed = (result["answer"] == passage["text"] and result["context"] == passage["context"]
                      and all(citation[k] == passage[k] for k in
                              ("alias", "document_fy", "physical_page", "source_sha256", "url")))
        elif passed and expected == "abstain":
            passed = not result["citations"]
        elif passed:
            passed = bool(result["citations"]) and row["expected"].split()[0] in result["answer"].split()
        details.append(dict(question=row["question"], expected=expected, actual=result["route"], passed=passed))
    return dict(count=len(details), passed=sum(d["passed"] for d in details),
                failures=[d for d in details if not d["passed"]])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", choices=METHODS, default=DEFAULT_METHOD)
    args = parser.parse_args()
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    original = verified_text(CONTRACT / "questions.csv", lock["questions_sha256"])
    challenge = verified_text(Path(__file__).with_name("retrieval_challenge.csv"), DIGEST)
    assistant = Assistant(args.method)
    report = {key: check(assistant, csv.DictReader(io.StringIO(text)))
              for key, text in (("development", original), ("challenge", challenge))}
    print(json.dumps(report, indent=2))
    if any(result["failures"] for result in report.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
