"""Build an offline, versioned metadata catalog from the locked MVP manifest."""
import json
import re
import sqlite3
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path

import yaml

from .mvp import BASE, CONFIG, process, signature
from .evidence_queue import OUT, digest, read, save, single_writer
from .readiness import sha

VERSION = "catalog-v1"
MANIFEST = "b01f63a5f135fd55aa3f5be8742f8a399f9a3637214409936fdbddc3748fd03f"
STATES = {"ap": "andhra_pradesh", "andhra_pradesh": "andhra_pradesh",
          "ts": "telangana", "tg": "telangana", "telangana": "telangana"}
DEMANDS = {"education": ("XII", "School Education", "III/7"),
           "health": ("XVI", "Medical and Health", "III/8"),
           "agriculture": ("XXVII", "Agriculture", "III/11")}
REPLIES = {"AU192_Isy66A": ("education", "2025-07-21", "academic"),
           "AU4894_tIMEab": ("agriculture", "2025-04-01", "crop"),
           "AU910_IsiqoO": ("health", "2024-11-29", "programme")}


def jurisdiction(label):
    key = re.sub(r"[-_ ]+", "_", label.strip().lower())
    if key not in STATES:
        raise ValueError(f"Not an MVP state: {label}")
    return STATES[key]


def year(label):
    start = int(label[:4])
    if start not in (2021, 2022, 2023) or label != f"{start}-{start-1999}":
        raise ValueError(f"Invalid MVP year: {label}")
    return start


def classify(r):
    state = jurisdiction(r["scope"])
    first, last = year(r["start"]), year(r["end"])
    sector, kind, rule = r["sector"], r["kind"], r["restriction"]
    if first > last or not rule or not r["url"].startswith("https://"):
        raise ValueError("Invalid scope or source")
    if sector not in DEMANDS and not (sector == "shared" and kind in {"accounts", "outcomes"}):
        raise ValueError(sector)
    fields = {}

    def put(key, value, evidence="locked selection", confidence="high", status="recorded"):
        if value is None:
            confidence, status = "unknown", "unresolved"
        fields[key] = dict(value=value, evidence=evidence, confidence=confidence, status=status)

    put("state", state)
    put("sector", sector)
    put("window_start", first)
    put("window_end_inclusive", last + 1)
    put("restriction", rule)
    put("format", Path(r["member"] or r["path"]).suffix.lower().lstrip("."))
    put("relevance", {"budget":"financial", "accounts":"financial", "outcomes":"performance",
                      "nhm":"programme", "table":"indicator"}[kind], "source role", "medium", "candidate")
    # Never assign one table year or estimate basis across an entire book.
    for key in ("publication_date", "table_year", "estimate_basis", "edition", "volume",
                "department", "grant", "language", "document_fy"):
        put(key, None, "not established at document level")
    put("period_type", "fiscal" if kind != "nhm" else "programme")
    if kind in {"budget", "accounts", "outcomes"}:
        if first != last:
            raise ValueError("Annual book spans multiple cycles")
        evidence = "cover p1; Phase 2.3 and Phase 3 cover review"
        put("document_fy", r["start"], evidence, "high", "checked")
        if kind == "budget":
            grant, department, volume = DEMANDS[sector]
            if rule != "Demand " + grant:
                raise ValueError("Conflicting demand")
            family = "budget_estimates"
            put("grant", grant, evidence + "; selected demand only")
            put("department", department, "MVP demand mapping")
            put("volume", volume, evidence)
            put("language", "en+te", "benchmark cover and table sample", "medium", "candidate")
        elif kind == "outcomes":
            family = "outcome_budget"
            put("volume", "VII/I", "volume selection and cover", "medium", "candidate")
        else:
            slot = rule.split(";")[0]
            prefix, fy, part = slot.split(":")
            code = prefix[-3:]
            family = {"358":"appropriation_accounts", "359":"finance_accounts"}[code]
            if jurisdiction(prefix[:-4]) != state or fy != r["start"] or part not in (
                ("all",) if code == "358" else ("I","II")
            ):
                raise ValueError(slot)
            if part != "all":
                put("volume", part, evidence, "high", "checked")
        put("family", family, evidence, "high", "checked")
    elif kind == "table":
        token, = [t for t in REPLIES if t in r["url"]]
        expected, answered, period = REPLIES[token]
        if sector != expected:
            raise ValueError("Wrong reply sector")
        put("family", "parliamentary_reply", "Lok Sabha reply p1", "high", "checked")
        put("issuer_scope", "union", "reply heading")
        put("reply_date", date.fromisoformat(answered).isoformat(), "reply p1; not publication date")
        put("period_type", period, "table heading; retain annual labels separately")
    else:
        if sector != "health" or not r["member"]:
            raise ValueError("Unexpected NHM selection")
        family = {"approval":"nhm_approval", "approval part 2":"nhm_approval",
                  "supplement":"nhm_supplement", "key deliverables":"nhm_deliverables",
                  "Sheet1":"nhm_deliverables"}[rule.split(" (")[0]]
        put("family", family, "NHM archive and selection rule", "medium", "candidate")
        if rule == "approval part 2":
            put("volume", "part 2", "archive member", "medium", "candidate")
        if rule == "supplement":
            put("edition", "supplement", "archive member", "medium", "candidate")
    return fields


def normalize(rows):
    versions = defaultdict(set)
    for r in rows:
        versions[r["url"]].add(r["root"])
    for r in rows:
        fields = classify(r)
        flags = []
        if len(versions[r["url"]]) > 1:
            flags.append("source_versions")
        if r["status"] == "review":
            flags.append("prior_review")
        if r["kind"] == "nhm":
            flags.append("confirm_programme_metadata")
        if r["sector"] == "shared":
            flags.append("match_heads_or_indicators")
        if r["kind"] == "table":
            flags.append("filter_state_period_and_units")
        key = sha(json.dumps(r, sort_keys=True).encode())
        yield dict(link_id=key, version=VERSION, sha256=r["sha256"], url=r["url"],
                   **{k: v["value"] for k,v in fields.items()}, review=";".join(flags),
                   approved=False, raw=r, provenance=fields)


def write_catalog(dest, records, requirements):
    db = sqlite3.connect(dest / "catalog.sqlite")
    try:
        db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE documents(sha256 TEXT PRIMARY KEY, format TEXT NOT NULL);
        CREATE TABLE links(link_id TEXT PRIMARY KEY, sha256 TEXT REFERENCES documents,
            state TEXT, sector TEXT, family TEXT, window_start INTEGER, window_end_inclusive INTEGER,
            url TEXT, restriction TEXT, review TEXT, approved INTEGER DEFAULT 0, raw TEXT);
        CREATE TABLE metadata(link_id TEXT REFERENCES links, field TEXT, value TEXT,
            evidence TEXT, confidence TEXT, status TEXT, PRIMARY KEY(link_id,field));
        CREATE TABLE requirements(id TEXT PRIMARY KEY, raw TEXT);
        """)
        with db:
            for r in records:
                db.execute("INSERT OR IGNORE INTO documents VALUES (?,?)", (r["sha256"],r["format"]))
                db.execute("""INSERT INTO links VALUES (:link_id,:sha256,:state,:sector,:family,
                    :window_start,:window_end_inclusive,:url,:restriction,:review,:approved,:raw)""",
                    dict(r, raw=json.dumps(r["raw"])))
                db.executemany("INSERT INTO metadata VALUES (?,?,?,?,?,?)",
                    [(r["link_id"], k, v["value"], v["evidence"], v["confidence"], v["status"])
                     for k,v in r["provenance"].items()])
            db.executemany("INSERT INTO requirements VALUES (?,?)",
                           [(r["id"],json.dumps(r)) for r in requirements])
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("SQLite integrity failure")
    finally:
        db.close()
    flat = [{k:r.get(k) for k in sorted(set().union(*(x.keys() for x in records)) - {"raw","provenance"})}
            for r in records]
    save(dest / "links.csv", flat)
    save(dest / "review.csv", [r for r in flat if r["review"]])
    with (dest / "catalog.jsonl").open("w", encoding="utf8") as f:
        for r in records:
            print(json.dumps(r, ensure_ascii=False), file=f)


def build():
    config = yaml.safe_load(CONFIG.read_text())
    process(config, False)
    inputs = signature()
    if inputs["documents.csv"] != MANIFEST:
        raise ValueError("Unreviewed manifest version")
    records = list(normalize(read(BASE / "documents.csv")))
    reqs = read(BASE / "requirements.csv")
    if (len(records), len({r["sha256"] for r in records}), len(reqs)) != (56,53,90):
        raise ValueError("Unexpected snapshot size")
    dest = OUT / VERSION
    if dest.exists():
        lock = json.loads((dest / "lock.json").read_text())
        if lock["inputs"] != inputs or any(digest(dest / k) != v for k,v in lock["outputs"].items()):
            raise ValueError("Catalog drift")
        print("Existing catalog verified")
        return
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        stage = Path(tmp) / VERSION
        stage.mkdir()
        write_catalog(stage, records, reqs)
        lock = dict(inputs=inputs, outputs={p.name:digest(p) for p in stage.iterdir()})
        (stage / "lock.json").write_text(json.dumps(lock, indent=2))
        stage.rename(dest)
    print(dest, len(records), "links;", sum(bool(r["review"]) for r in records), "review links")


if __name__ == "__main__":
    with single_writer():
        build()
