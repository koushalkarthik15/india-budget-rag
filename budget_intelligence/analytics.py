"""Read-only, exact-scope lookups against the approved local evidence."""
import argparse
import csv
import io
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from .retrieval import lookup_text, plan, verified_text

FINANCE = Path("data/phase4/rbi-v1")
OUTCOMES = Path("data/phase4/outcomes-v1")
LOCK = Path("docs/evidence-validation/freeze.json")
GROUPS = {"education": "education_group", "health": "health_family",
          "agriculture": "agriculture_allied"}
YEARS = ("2021-22", "2022-23", "2023-24")
STAGES = ("BE", "RE", "actual")
CRORE = 10_000_000


def ledger(name):
    digest = json.loads(LOCK.read_text(encoding="utf-8"))[name]
    return list(csv.DictReader(io.StringIO(verified_text(Path(name), digest))))


def workbook_references():
    sources = {r["file_id"]: r for r in ledger("docs/structured-sources/sources.csv")}
    refs = {}
    for cell in ledger("docs/structured-sources/cells.csv"):
        source = sources[cell["file_id"]]
        group = cell["item"]
        if group in ("medical_public_health", "family_welfare"):
            group = "health_family"
        key = (source["state"], cell["fy"], group, cell["stage"])
        refs.setdefault(key, []).append({
            **source, "cell": cell["cell"], "item": cell["item"],
            "inr": Decimal(cell["lakhs"]) * 100_000,
        })
    return refs


def read_fact(db, key, references):
    fact = db.execute("""
        SELECT inr, crore, lineage FROM facts
        WHERE state=? AND fy=? AND sector=? AND stage=? AND status='validated'
    """, key).fetchone()
    if fact is None:
        raise ValueError("Missing validated financial observation")
    citations = [dict(r) for r in db.execute("""
        SELECT s.*, c.cell, c.item, c.inr FROM components c
        JOIN sources s USING(file_id, state, appendix)
        WHERE c.state=? AND c.fy=? AND c.sector=? AND c.stage=?
        ORDER BY CAST(c.file_id AS INTEGER), c.cell
    """, key)]
    def locator(row):
        return row["file_id"] + ":" + row["cell"]

    if (not citations or sorted(citations, key=locator) != sorted(references, key=locator)
            or sorted(fact["lineage"].split(";")) != sorted(map(locator, citations))
            or sum(c["inr"] for c in citations) != fact["inr"]
            or Decimal(fact["crore"]) * CRORE != fact["inr"]):
        raise ValueError(f"Financial evidence mismatch for {key}")
    state, fy, group, stage = key
    return dict(state=state, fy=fy, sector=group, stage=stage, inr=fact["inr"],
                crore=fact["crore"], citations=citations)


def financial_facts():
    refs = workbook_references()
    with closing(sqlite3.connect((FINANCE / "finance.sqlite").resolve().as_uri() + "?mode=ro",
                                 uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        records = {}
        for state in ("AP", "TS"):
            for fy in YEARS:
                for sector, group in GROUPS.items():
                    for stage in STAGES:
                        key = (state, fy, group, stage)
                        records[state, fy, sector, stage] = read_fact(db, key, refs[key])
        return records


def indicators():
    sources = {r["id"]: r for r in ledger("docs/outcomes/sources.csv")}
    rows = [json.loads(line) for line in (OUTCOMES / "outcomes.jsonl").read_text(
        encoding="utf-8").splitlines()]
    if rows != ledger("docs/outcomes/observations.csv"):
        raise ValueError("Outcome evidence mismatch")
    result = {}
    for row in rows:
        citations = [sources[row["source_id"]], sources[row["check_id"]]]
        if ([c["page"] for c in citations] != [row["page"], row["check_page"]]
                or any(c["period_type"] != row["period_type"] for c in citations)):
            raise ValueError("Indicator citation mismatch")
        key = (row["state"], row["metric"], row["period_type"], row["period"])
        result[key] = dict(row, citations=citations)
    return result


def compare(base, current):
    """Change from base to current. A cross-stage ratio is only defined against BE."""
    dimensions = [k for k in ("state", "fy", "stage") if base[k] != current[k]]
    if (base["sector"] != current["sector"] or len(dimensions) != 1
            or (dimensions == ["stage"] and base["stage"] != "BE")
            or (dimensions == ["fy"] and base["fy"] >= current["fy"])):
        raise ValueError("Compare one dimension within one group, using BE or earlier FY first")
    change = current["inr"] - base["inr"]
    result = dict(base=base, current=current, change_inr=change,
                  change_percent=Decimal(change) * 100 / base["inr"] if base["inr"] else None)
    if dimensions == ["stage"] and current["stage"] == "actual":
        result["execution_percent"] = (Decimal(current["inr"]) * 100 / base["inr"]
                                       if base["inr"] else None)
    return result


class UnsupportedLookup(ValueError):
    """The question cannot be mapped to one supported observation."""


def lookup(records, key):
    if key not in records:
        raise UnsupportedLookup("Unsupported scope or missing observation")
    return records[key]


def answer(question):
    """Accept only simple aggregate or indicator questions with explicit periods."""
    scope = plan(question)
    text = lookup_text(question).strip(" ?.")
    state = r"(?:ap|andhra pradesh|ts|tg|telangana)"
    prefix = rf"(?:what (?:was|is) (?:the )?)?{state} "
    period = re.escape(scope.year)
    if scope.route == "sql":
        if re.fullmatch(rf"how much did {state} spend on (?:health|education|agriculture) "
                        rf"in (?:fy )?{period}", text):
            return lookup(financial_facts(), (scope.state, scope.year, scope.sector, "actual"))
        match = re.fullmatch(prefix + r"(?:health|education|agriculture)(?: group| and allied)? "
                             r"(be|re|actual|budget estimate|revised estimate|actual expenditure)"
                             rf" (?:in|for) (?:fy )?{period}", text)
        if match and ("and allied" not in text or scope.sector == "agriculture"):
            stage = {"be": "BE", "budget estimate": "BE", "re": "RE",
                     "revised estimate": "RE"}.get(match[1], "actual")
            return lookup(financial_facts(), (scope.state, scope.year, scope.sector, stage))
    if scope.route == "indicator":
        if re.fullmatch(rf"(?:what (?:was|is) (?:the )?)?(?:imr|infant mortality(?: rate)?) "
                        rf"in {state} in (?:calendar year )?{period}", text):
            return lookup(indicators(), (scope.state, "infant_mortality", "calendar", scope.year))
        for term, metric, kind in (("secondary dropout", "secondary_dropout", "school"),
                                   ("rice yield", "rice_yield", "crop"),
                                   ("(?:imr|infant mortality)", "infant_mortality", "calendar")):
            lead = r"(?:(?:what was|show) (?:the )?)?"
            if metric == "rice_yield":
                lead = rf"(?:{lead}|how much )"
            metric_first = (rf"{lead}{term} (?:was recorded )?in {state} (?:for|in) (?:the )?"
                            rf"(?:{kind} year {period}|{period} {kind} year)")
            if (re.fullmatch(prefix + rf"{term} in {kind} year {period}", text)
                    or re.fullmatch(metric_first, text)):
                return lookup(indicators(), (scope.state, metric, kind, scope.year))
    raise UnsupportedLookup("Specify one supported aggregate and stage or indicator and period type")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="?")
    parser.add_argument("--compare", nargs=4, action="append", metavar=("STATE", "FY", "SECTOR", "STAGE"))
    args = parser.parse_args()
    try:
        if args.compare:
            if args.question or len(args.compare) != 2:
                parser.error("Supply exactly two --compare groups without a question")
            facts = financial_facts()
            result = compare(*(lookup(facts, tuple(key)) for key in args.compare))
        elif args.question:
            result = answer(args.question)
        else:
            parser.error("Provide a question or two --compare groups")
        print(json.dumps(result, indent=2, default=str))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
