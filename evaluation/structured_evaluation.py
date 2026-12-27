"""Compare application results with local exports and frozen development questions."""
import csv
import io
import json

from budget_intelligence.analytics import FINANCE, GROUPS, OUTCOMES, answer, financial_facts, indicators
from budget_intelligence.retrieval import CONTRACT, verified_text


def exported(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    facts = financial_facts()
    observations = indicators()
    actual = []
    for row in facts.values():
        lineage = ";".join(c["file_id"] + ":" + c["cell"] for c in row["citations"])
        actual.append({**{k: str(v) for k, v in row.items() if k != "citations"},
                       "lineage": lineage, "status": "validated"})
    expected = exported(FINANCE / "facts.csv")
    if len(actual) != 54 or sorted(actual, key=fact_key) != sorted(expected, key=fact_key):
        raise ValueError("Finance export mismatch")
    observed = [{k: v for k, v in row.items() if k != "citations"} for row in observations.values()]
    if len(observed) != 18 or observed != exported(OUTCOMES / "outcomes.csv"):
        raise ValueError("Indicator export mismatch")
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    data = verified_text(CONTRACT / "questions.csv", lock["questions_sha256"])
    results = []
    for q in csv.DictReader(io.StringIO(data)):
        if q["route"] not in ("sql", "indicator"):
            continue
        row = answer(q["question"])
        if q["route"] == "sql":
            value = row["crore"] + " crore"
        else:
            value = f"{row['value']} {row['unit'].replace('_', ' ')} {row['period_type']} period"
        sector = GROUPS[q["sector"]] if q["route"] == "sql" else q["sector"]
        if (value != q["expected"] or row["state"] != q["state"] or row["sector"] != sector
                or row.get("fy", row.get("period")) != q["document_fy"]):
            raise ValueError(q["question"])
        results.append((q["question"], value))
    print(json.dumps(dict(financial=len(actual), indicators=len(observed), answers=results), indent=2))


def fact_key(row):
    return tuple(row[k] for k in ("state", "sector", "fy", "stage"))


if __name__ == "__main__":
    main()
