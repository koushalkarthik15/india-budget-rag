"""Run from project root. No dependency on the legacy scraper or its manifests."""

import argparse
import csv
import json
import logging
import os
import sqlite3
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from .http import digest, index_page, retry, transfer, redact
from .sources import REGISTRY, account_links, plan, components, SPLIT, overrides

ROOT = Path("data/acquisition")
KA_PART = "karnataka-359:2024-25:II/part2"
INBOX = {"PAB": "PAB.pdf", KA_PART: "KA_FA_2024_25_VOL_II_PART_II.pdf"}
# Scanned cover reviewed manually; do not trust a replacement by filename alone.
KA_DIGEST = "b61050b1b1858789d6802233b5d3851bc8b715ceea47c2128880be68c5435ed2"
AUDIT = Path("data/audits/phase-0.5/inventory.csv")
CHECK = r"""
import sys, re
import pymupdf as fitz
with fitz.open(sys.argv[1], filetype='pdf') as doc:
    if not doc.is_pdf or doc.needs_pass or doc.is_repaired or len(doc)<1:
        sys.exit(1)
    doc.load_page(0)
    doc.load_page(len(doc)-1)
    if sys.argv[2]=="PAB":
        text=" ".join(doc[i].get_text().lower() for i in range(min(5,len(doc))))
        if not ("telangana" in text and "samagra" in text and
                ("pab" in text or "project approval board" in text) and
                re.search(r"2024\s*[-/–]\s*(?:20)?25",text)):
            sys.exit("Unconfirmed Telangana Samagra Shiksha PAB 2024-25; inspect cover")
    print(len(doc))
"""


def inspect_pdf(path, key=""):
    with path.open("rb") as f:
        if not f.read(8).startswith(b"%PDF-"):
            raise ValueError("Not a PDF")
        f.seek(max(0, path.stat().st_size - 4096))
        if b"%%EOF" not in f.read():
            raise ValueError("Missing PDF end marker")
    check = subprocess.run(
        [sys.executable, "-B", "-c", CHECK, str(path), key],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if check.returncode:
        raise ValueError(f"PDF rejected or parser unavailable: {check.stderr[-200:]}")
    return int(check.stdout.strip().splitlines()[-1])


@contextmanager
def single_writer():
    """OS lock releases even on an interrupted PowerShell session."""
    with (ROOT / "writer.lock").open("a+b") as f:
        f.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def legacy():
    by_url, by_hash = {}, {}
    if AUDIT.exists():
        with AUDIT.open(encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                path = Path(row["path"])
                if path.parts[:1] != ("downloads",) or ".." in path.parts:
                    continue
                by_hash[row["sha256"]] = path
                if row["url"]:
                    by_url[row["url"]] = (path, row["sha256"])
    return by_url, by_hash


def acquire(key, url, known):
    urls, hashes = known
    if url in urls:
        path, sha = urls[url]
        if path.is_file() and digest(path) == sha:
            return url, sha, str(path), inspect_pdf(path, key)
    import hashlib

    part = ROOT / "partial" / (hashlib.sha256(url.encode()).hexdigest() + ".part")
    if key in INBOX and url == f"manual:{key}":
        original = ROOT / "inbox" / INBOX[key]
        limit = 512 if key == KA_PART else 200
        if original.is_symlink() or original.stat().st_size > limit * 1024**2:
            raise ValueError("Invalid manual PDF")
        shutil.copyfile(original, part)
        resolved = url
    elif key == "karnataka-359:2022-23:II":
        resolved = retry(lambda: transfer(url, part, 512 * 1024**2))
    else:
        resolved = retry(lambda: transfer(url, part))
    sha = digest(part)
    try:
        if key == KA_PART and url.startswith("manual:") and sha != KA_DIGEST:
            raise ValueError("Unreviewed Karnataka Part II file")
        pages = inspect_pdf(part, key)
    except Exception:
        dest = ROOT / "review" / (sha + ".bin")
        if not dest.exists():
            part.rename(dest)
        logging.warning("%s rejected body: %s", key, dest)
        raise
    target = ROOT / "objects" / (sha + ".pdf")
    old = hashes.get(sha)
    if old and old.is_file() and digest(old) == sha:
        target = old
    if target.exists():
        if digest(target) != sha:
            raise ValueError("Stored hash mismatch; preserve for investigation")
        part.unlink()
    else:
        part.rename(target)
    return resolved, sha, str(target), pages


def record(db, slot, status, url="", result=None, error=""):
    key, row, fy, vol = slot
    with db:
        db.execute(
            """INSERT INTO events
        (slot,scope,series,fy,volume,source,url,status,resolved,sha256,path,pages,error)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                key,
                row["scope"],
                row["evidence"],
                fy,
                vol,
                row["url"],
                redact(url),
                status,
                *(result or ("", "", "", 0)),
                redact(error),
            ),
        )


def latest(db):
    return {
        r["slot"]: dict(r)
        for r in db.execute(
            "SELECT * FROM events WHERE id IN (SELECT MAX(id) FROM events GROUP BY slot)"
        )
    }


def report(db, slots):
    history = latest(db)
    for row in history.values():
        row["error"] = redact(row["error"])
    physical = [history[k] for k, *_ in components(slots)]
    rows = []
    for slot in slots:
        key, _, fy, vol = slot
        parts = [history[k] for k, *_ in components([slot])]
        if key not in SPLIT:
            rows.append(parts[0])
            continue
        valid = all(p["status"] in ("stored", "verified") for p in parts)
        distinct = len({p["sha256"] for p in parts}) == 2
        state = "incomplete"
        if valid and distinct:
            state = (
                "verified"
                if all(p["status"] == "verified" for p in parts)
                else "stored"
            )
        row = dict(
            parts[0],
            slot=key,
            volume=vol,
            status=state,
            pages=sum(p["pages"] for p in parts),
            error="Duplicate parts"
            if valid and not distinct
            else "; ".join(p["error"] for p in parts if p["error"]),
        )
        for field in ("id", "url", "resolved", "path", "sha256"):
            row[field] = " | ".join(str(p[field]) for p in parts)
        rows.append(row)
    passed = sum(r["status"] == "verified" for r in rows)
    complete = sum(r["status"] in ("stored", "verified") for r in rows)
    core = [r for r in rows if r["fy"] == "2024-25" and r["volume"] != "pdf"]
    core_ok = sum(r["status"] == "verified" for r in core)
    summary = dict(
        expected=len(rows),
        components=len(physical),
        components_verified=sum(p["status"] == "verified" for p in physical),
        stored_or_verified=complete,
        verified=passed,
        verified_percent=round(100 * passed / len(rows), 2),
        core_verified=core_ok,
        core_expected=len(core),
        ready_for_manual_review=passed * 100 >= 95 * len(rows)
        and core_ok == len(core)
        and len(core) >= 15
        and not any(r["status"] == "incomplete" for r in rows),
    )
    with (ROOT / "manifest.tmp").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (ROOT / "manifest.tmp").replace(ROOT / "manifest.csv")
    with (ROOT / "components.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(physical[0]))
        writer.writeheader()
        writer.writerows(physical)
    (ROOT / "summary.json").write_text(json.dumps(summary, indent=2))
    logging.info("%s", summary)
    return summary


def run(args):
    slots = list(plan())
    slots.sort(key=lambda s: (s[2] != "2024-25", s[2], s[0]))
    db = sqlite3.connect(ROOT / "registry.sqlite")
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, slot TEXT, scope TEXT,
        series TEXT, fy TEXT, volume TEXT, source TEXT, url TEXT, status TEXT,
        resolved TEXT, sha256 TEXT, path TEXT, pages INTEGER, error TEXT)""")
    history = latest(db)
    jobs = list(components(slots))
    for slot in jobs:
        # Migrate only the known legacy Karnataka Part I; never trust a parent as both.
        if slot[0] == "karnataka-359:2023-24:II/part1" and slot[0] not in history:
            old = history.get(slot[0].split("/")[0])
            if (
                old
                and old["status"] in ("stored", "verified")
                and "-Part-I-Finance-Accounts-Vol-II-" in old["url"]
            ):
                record(
                    db,
                    slot,
                    old["status"],
                    old["url"],
                    tuple(old[k] for k in ("resolved", "sha256", "path", "pages")),
                )
                continue
        if slot[0] not in history or history[slot[0]]["source"] != slot[1]["url"]:
            record(db, slot, "pending")
    history = latest(db)
    known = legacy()
    indexes = {}
    count = 0
    try:
        for slot in jobs:
            key, row, fy, vol = slot
            last = history[key]
            if args.command == "status":
                break
            if args.command == "verify":
                if last["status"] not in ("stored", "verified"):
                    continue
                try:
                    path = Path(last["path"])
                    if (
                        digest(path) != last["sha256"]
                        or inspect_pdf(path, key) != last["pages"]
                    ):
                        raise ValueError("Digest or page count changed")
                    record(
                        db,
                        slot,
                        "verified",
                        last["url"],
                        (last["resolved"], last["sha256"], last["path"], last["pages"]),
                    )
                except Exception as e:
                    record(db, slot, "failed", last["url"], error=str(e))
                    logging.error("%s %s", key, e)
                continue
            if last["status"] in ("stored", "verified") and not args.refresh:
                if Path(last["path"]).is_file():
                    continue
            if args.limit and count >= args.limit:
                break
            count += 1
            url = ""
            source = row["url"]
            try:
                if key in INBOX and (ROOT / "inbox" / INBOX[key]).is_file():
                    url = f"manual:{key}"
                elif vol == "pdf":
                    url = overrides().get(key, source)
                else:
                    if source not in indexes:
                        try:
                            indexes[source] = account_links(
                                retry(lambda: index_page(source)), source, vol != "all"
                            )
                        except Exception as e:
                            indexes[source] = str(e)
                    links = indexes[source]
                    if isinstance(links, str):
                        raise ValueError(links)
                    candidates = links.get((fy, vol), set())
                    if len(candidates) != 1:
                        raise ValueError(
                            f"Expected one matching link: {sorted(candidates)}"
                        )
                    url = next(iter(candidates))
                logging.info("Collecting %s", key)
                result = acquire(key, url, ({}, known[1]) if args.refresh else known)
                record(db, slot, "stored", url, result)
            except Exception as e:
                record(db, slot, "failed", url, error=str(e))
                logging.error("%s: %s", key, redact(e))
    finally:
        summary = report(db, slots)
        db.close()
    if args.command == "verify":
        return 0 if summary["ready_for_manual_review"] else 2
    return (
        0
        if args.command == "status" or summary["stored_or_verified"] == len(slots)
        else 2
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "verify", "status", "recover"])
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--refresh", action="store_true", help="Fetch new versions of completed slots"
    )
    args = parser.parse_args()
    if not REGISTRY.exists() or (args.limit is not None and args.limit < 1):
        parser.error("Use project root and a positive limit")
    for name in ("partial", "objects", "review", "inbox"):
        (ROOT / name).mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(ROOT / "recovery.log", encoding="utf8"),
        ],
    )
    with single_writer():
        if args.command == "recover":
            if args.refresh or args.limit:
                parser.error(
                    "recover is targeted and includes verification; omit flags"
                )
            args.command = "run"
            run(args)
            args.command = "verify"
        return run(args)


if __name__ == "__main__":
    sys.exit(main())
