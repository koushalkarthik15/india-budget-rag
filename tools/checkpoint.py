"""Create a new pre-processing recovery bundle. Stop acquisition before running."""

from pathlib import Path
import csv, hashlib, zipfile, sqlite3, json, datetime
from acquisition.__main__ import single_writer


def digest(f):
    return hashlib.file_digest(f, "sha256").hexdigest()


def create(dest):
    dest.mkdir()
    paths = [p for p in Path(".").iterdir() if p.is_file()]
    for folder in (
        "downloads",
        "data/acquisition",
        "data/corrupted_pdfs",
        "data/manifests",
        "configs",
        "docs",
        "tests",
        "scraper",
        "acquisition",
        "tools",
    ):
        paths.extend(
            p
            for p in Path(folder).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.name != "writer.lock"
        )
    paths.extend(
        map(
            Path,
            [
                "data/processed/processed_manifest.csv",
                "data/audits/phase-0.5/inventory.csv",
            ],
        )
    )
    db = sqlite3.connect("file:data/acquisition/registry.sqlite?mode=ro", uri=True)
    assert db.execute("pragma integrity_check").fetchone()[0] == "ok"
    db.close()
    expected = {
        r["path"]: r["sha256"]
        for r in csv.DictReader(
            open("data/audits/phase-0.5/inventory.csv", encoding="utf-8-sig")
        )
    }
    for r in csv.DictReader(
        open("data/acquisition/components.csv", encoding="utf-8-sig")
    ):
        expected[Path(r["path"]).as_posix()] = r["sha256"]
    records = {}
    archive = dest / "project.zip"
    with zipfile.ZipFile(archive, "x") as z:
        for p in sorted(paths):
            name = p.as_posix()
            with p.open("rb") as f:
                records[name] = digest(f)
            z.write(p, name)
    if not expected.items() <= records.items():
        raise RuntimeError("Evidence drift")
    with zipfile.ZipFile(archive) as z:
        for n, h in records.items():
            with z.open(n) as f:
                if digest(f) != h:
                    raise RuntimeError(n)
    (dest / "inventory.json").write_text(json.dumps(records, indent=2))
    with archive.open("rb") as f:
        result = dict(
            files=len(records),
            evidence=len(expected),
            bytes=archive.stat().st_size,
            sha256=digest(f),
            utc=datetime.datetime.now(datetime.UTC).isoformat(),
        )
    (dest / "verified.json").write_text(json.dumps(result, indent=2))
    print(result)


if __name__ == "__main__":
    with single_writer():
        create(Path.home() / "budget-rag-preservation-phase-1")
