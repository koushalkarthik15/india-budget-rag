"""Read existing products; publish only scoped ICM verification receipts."""
import argparse
import csv
import hashlib
import json
import sqlite3
from contextlib import closing
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MVP = "data/phase2/mvp-v1.1/"
CAT = "data/phase2/catalog-v2/links.csv"
RBI = "data/phase4/rbi-v1/"
CORPUS = "data/phase5/corpus-v1/"


def rows(path):
    with (ROOT / path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def query(path, sql):
    with closing(sqlite3.connect((ROOT / path).as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(sql).fetchall()


def digest(path, expected, normalize=False):
    data = (ROOT / path).read_bytes()
    if normalize:
        data = data.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("digest mismatch: " + path)


def sources(path):
    return {row["sha256"] for row in rows(path)}


def matches(row):
    value = Decimal(row["value"])
    # The secondary dropout comparison series publishes one decimal.
    if row["metric"] == "secondary_dropout":
        value = value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return value.is_finite() and value == Decimal(row["check_value"])


def verify(stage):
    if stage == 1:
        return (bool(rows("data/audits/phase-0.5/inventory.csv")) and
                query("data/processing-v1/registry.sqlite", "pragma integrity_check") == [("ok",)])
    if stage == 2:
        records = rows("data/acquisition/components.csv")
        return len(records) == 77 and all(r["status"] == "verified" for r in records)
    if stage == 3:
        return (len(sources(MVP + "documents.csv")) == 53 and
                len(rows(MVP + "renders.csv")) == 48)
    if stage == 4:
        links = rows(CAT)
        return (len(links) == len({r["link_id"] for r in links}) == 56 and
                sources(CAT) == sources(MVP + "documents.csv"))
    if stage == 5:
        report = rows("data/phase4/native/report.csv")
        return (len(report) == 53 and {r["key"] for r in report} == sources(CAT)
                and all(r["state"] in {"staged", "review"} for r in report))
    if stage == 6:
        facts = query(RBI + "finance.sqlite", "select state,fy,sector,stage,inr,status from facts")
        exported = [(r["state"], r["fy"], r["sector"], r["stage"], int(r["inr"]), r["status"])
                    for r in rows(RBI + "facts.csv")]
        return (len(facts) == len({r[:4] for r in facts}) == 54 and
                sorted(facts) == sorted(exported) and all(r[-1] == "validated" for r in facts))
    if stage == 7:
        obs = rows("data/phase4/outcomes-v1/outcomes.csv")
        return (len(obs) == len({(r["state"], r["metric"], r["period"]) for r in obs}) == 18
                and all(matches(r) and r["achievement"] == "unknown" for r in obs))
    if stage == 8:
        pins = json.loads((ROOT / "docs/evidence-validation/freeze.json").read_bytes())
        for path, expected in pins.items():
            digest(path, expected, True)
        report = json.loads((ROOT / "data/phase5/validation.json").read_bytes())
        digest("data/phase5/passages.jsonl", report["passages_sha"])
        return len(pins) == 7
    pins = json.loads((ROOT / "docs/narrative-corpus/freeze.json").read_bytes())
    digest(CORPUS + "passages.jsonl", pins["sha256"])
    digest(CORPUS + "retrieval.jsonl", pins["retrieval_sha256"])
    digest("docs/narrative-corpus/questions.csv", pins["questions_sha256"], True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", nargs="?", type=int, choices=range(1, 10))
    stage = parser.parse_args().stage
    for number in [stage] if stage else range(1, 10):
        folder, = (ROOT / "stages").glob(f"{number:02}_*")
        target = folder / "output/check.md"
        target.parent.mkdir(exist_ok=True)
        try:
            result = "pass" if verify(number) else "fail: artifact mismatch; see contract"
        except (OSError, ValueError, KeyError, InvalidOperation, sqlite3.Error, csv.Error) as exc:
            result = "fail: " + str(exc).splitlines()[0]
        target.write_text(f"{result}\n# {folder.name}: local artifact check\n"
                          "Scope: [contract](../CONTEXT.md). Not release approval.\n",
                          encoding="utf-8")
        print(folder.name, result)
        if result != "pass":
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
