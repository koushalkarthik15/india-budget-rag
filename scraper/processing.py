"""Offline, single-writer processing of verified components into page evidence."""

import argparse
import csv
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pymupdf as fitz

ROOT = Path("data/processing-v1")
VERSION = "native-v1/" + fitz.VersionBind


@dataclass(frozen=True)
class Component:
    slot: str
    scope: str
    series: str
    fy: str
    volume: str
    source: str
    url: str
    sha256: str
    pages: int
    path: Path

    @classmethod
    def read(cls, row):
        if row.get("status") != "verified":
            raise ValueError("Only verified components are eligible")
        values = {k: str(row.get(k) or "").strip() for k in cls.__annotations__}
        if not all(values.values()) or not re.fullmatch(
            "[0-9a-f]{64}", values["sha256"]
        ):
            raise ValueError("Missing identity or invalid digest")
        values["pages"] = int(values["pages"])
        path = Path(values["path"]).resolve()
        if values["pages"] < 1 or not any(
            path.is_relative_to(Path(base).resolve())
            for base in ("downloads", "data/acquisition/objects")
        ):
            raise ValueError("Unexpected path or page count")
        values["path"] = path
        return cls(**values)


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def extract(path, dest, expected):
    """Worker only. Keep tables and OCR out of unreviewed native evidence."""
    flagged = 0
    with fitz.open(path) as doc, dest.open("x", encoding="utf8") as f:
        if not doc.is_pdf or doc.is_repaired or doc.needs_pass or len(doc) != expected:
            raise ValueError("PDF structure or page count mismatch")
        for i, page in enumerate(doc, 1):
            text = page.get_text()
            compact = "".join(text.split())
            issue = None
            if len(compact) < 80:
                issue = "ocr_review"
            elif sum(ord(c) < 32 or c == "\ufffd" for c in compact) * 100 >= len(
                compact
            ):
                issue = "encoding_review"
            flagged += int(issue is not None)
            f.write(
                json.dumps(dict(page=i, text=text, issue=issue), ensure_ascii=False)
                + "\n"
            )
    print(flagged)


def process(db, c, timeout):
    key = (c.slot, c.sha256, VERSION)
    signature = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    last = db.execute(
        "SELECT state,artifact,digest,metadata FROM attempts WHERE slot=? AND sha=? AND version=? ORDER BY id DESC LIMIT 1",
        key,
    ).fetchone()
    metadata=json.dumps(c.__dict__,default=str)
    try:
        if (last and last[0] in ("native_ready","review") and last[3]==metadata
            and checksum(c.path)==c.sha256 and checksum(Path(last[1]))==last[2]):
            return
    except OSError:
        pass  # Retry missing artifacts; source errors are recorded below.
    with db:
        attempt = db.execute(
            "INSERT INTO attempts(slot,sha,version,state,metadata) VALUES(?,?,?,'running',?)",
            (*key, metadata),
        ).lastrowid
    artifact = ROOT / f"{signature}-{attempt}.jsonl"
    temp = artifact.with_suffix(".part")
    try:
        if checksum(c.path) != c.sha256:
            raise ValueError("Source hash mismatch")
        worker = subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).resolve()),
                "--worker",
                str(c.path),
                str(temp),
                str(c.pages),
            ],
            timeout=timeout,
            capture_output=True,
            text=True,
            errors="replace",
        )
        if worker.returncode:
            raise RuntimeError(worker.stderr[-500:] or "Parser exited unexpectedly")
        flagged = int(worker.stdout.strip().splitlines()[-1])
        if checksum(c.path) != c.sha256:
            raise ValueError("Source changed during extraction")
        digest = checksum(temp)
        temp.rename(artifact)
        with db:
            db.execute(
                "UPDATE attempts SET state=?,artifact=?,digest=?,flagged=?,finished=CURRENT_TIMESTAMP WHERE id=?",
                (
                    "review" if flagged else "native_ready",
                    str(artifact),
                    digest,
                    flagged,
                    attempt,
                ),
            )
    except Exception as e:
        with db:
            db.execute(
                "UPDATE attempts SET state='failed',reason=?,finished=CURRENT_TIMESTAMP WHERE id=?",
                (str(e), attempt),
            )


def run(manifest, limit, timeout):
    with manifest.open(encoding="utf-8-sig", newline="") as f:
        records = [Component.read(r) for r in csv.DictReader(f)]
    if not records or len({r.slot for r in records}) != len(records):
        raise ValueError("Empty or duplicate component slots")
    ROOT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(ROOT / "registry.sqlite")
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS attempts(
        id INTEGER PRIMARY KEY, slot TEXT, sha TEXT, version TEXT, metadata TEXT,
        state TEXT CHECK(state IN ('running','interrupted','failed','review','native_ready')),
        artifact TEXT,digest TEXT,flagged INTEGER,reason TEXT,
        started TEXT DEFAULT CURRENT_TIMESTAMP,finished TEXT)""")
        if limit == 0:
            print(f"Registry initialized; {len(records)} component contracts validated")
            return 0
        with db:
            db.execute(
                "UPDATE attempts SET state='interrupted',finished=CURRENT_TIMESTAMP WHERE state='running'"
            )
        results = []
        for c in records[:limit]:
            process(db, c, timeout)
            results.append(
                db.execute(
                    "SELECT slot,sha,state,flagged,artifact,reason FROM attempts WHERE slot=? AND sha=? AND version=? ORDER BY id DESC LIMIT 1",
                    (c.slot, c.sha256, VERSION),
                ).fetchone()
            )
        with (ROOT / "report.tmp").open("w", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            w.writerow(
                ["slot", "sha256", "state", "flagged_pages", "artifact", "reason"]
            )
            w.writerows(results)
        (ROOT / "report.tmp").replace(ROOT / "report.csv")
        return int(any(r[2] == "failed" for r in results))
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", action="store_true", help="Validate manifest and create registry only")
    parser.add_argument(
        "--manifest", type=Path, default=Path("data/acquisition/components.csv")
    )
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    if min(args.limit, args.timeout) < 1:
        parser.error("Positive limits required")
    from filelock import FileLock

    ROOT.mkdir(parents=True, exist_ok=True)
    with FileLock(str(ROOT / "run.lock"), timeout=0):
        return run(args.manifest, 0 if args.init else args.limit, args.timeout)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        extract(Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]))
    else:
        sys.exit(main())
