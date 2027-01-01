"""Stage official PDFs and page leads for human review. No evidence promotion."""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
import requests
from filelock import FileLock

from . import http
from .text_quality import review_text

ROOT = Path("data/acquisition/narrative-review")
SOURCES = {
    "ts-outlook-2022": "https://des.telangana.gov.in/publications/SEO2022.pdf",
    "ts-outlook-2023": "https://www.des.telangana.gov.in/publications/Telangana-Socio-Economic-Outlook-2023.pdf",
    "ts-outlook-2024": "https://des.telangana.gov.in/publications/Socio%20Economic%20Outlook-2024.pdf",
    **{f"ap-survey-{year}": url for year, url in
       zip(("2021-22", "2022-23", "2023-24"), http.AP_SURVEYS, strict=True)},
}
# Publication year is not a claim year. Review every period before use.
TOPICS = {
    "education": r"drop[\s-]?outs?|school retention|school attendance|secondary education",
    "health": r"infant mortality|new[\s-]?borns?|neonatal|infant survival|SNCU|IMR",
    "agriculture": r"rice yield|paddy|crop insurance|crop productivity|farm mechani[sz]ation",
}


def inspect_pdf(path):
    with path.open("rb") as stream:
        if not stream.read(1024).lstrip().startswith(b"%PDF-"):
            raise ValueError("Response is not a PDF")
    with pymupdf.open(path, filetype="pdf") as doc:
        if doc.needs_pass or not doc.page_count:
            raise ValueError("Encrypted or empty PDF")
        return doc.page_count


def stage(root, name, url):
    record = root / (name + ".json")
    if record.exists():
        meta = json.loads(record.read_text(encoding="utf-8"))
        if meta["source_url"] != url or not re.fullmatch("[0-9a-f]{64}", meta["sha256"]):
            raise ValueError("Cached source identity changed")
        path = root / (meta["sha256"] + ".pdf")
        if http.digest(path) != meta["sha256"]:
            raise ValueError("Cached PDF hash mismatch")
        return meta, path

    part = root / (name + ".part")
    final = http.retry(lambda: http.transfer(url, part))
    pages = inspect_pdf(part)
    sha = http.digest(part)
    path = root / (sha + ".pdf")
    if path.exists():
        if http.digest(path) != sha:
            raise ValueError("Conflicting cached PDF")
        part.unlink()
    else:
        part.rename(path)
    meta = dict(source_url=url, resolved_url=final, sha256=sha, pages=pages,
                downloaded_utc=datetime.now(timezone.utc).isoformat(), status="unverified")
    temp = record.with_suffix(".tmp")
    temp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    temp.replace(record)
    return meta, path


def leads(path, meta, issues=None, tessdata=None):
    with pymupdf.open(path) as doc:
        for page in doc:
            text, method, reason = review_text(page, tessdata)
            if issues is not None and reason != "native":
                issues.append(dict(sha256=meta["sha256"], physical_page=page.number + 1,
                                   reason=reason, extraction=method))
            for sector, pattern in TOPICS.items():
                hit = re.search(rf"\b(?:{pattern})\b", text, re.I)
                if hit:
                    yield dict(source_url=meta["source_url"], sha256=meta["sha256"],
                               physical_page=page.number + 1, sector=sector, term=hit.group(),
                               excerpt=text[max(0, hit.start()-110):hit.end()+180],
                               status="unverified", document_fy=None, extraction=method)


def run(root, sources, *, cached_only=False, tessdata=None):
    root.mkdir(parents=True, exist_ok=True)
    failures = []
    seen = set()
    with FileLock(str(root / "review.lock"), timeout=0):
        queue = root / "candidates.jsonl"
        review = root / "extraction-review.jsonl"
        issues = []
        temp = queue.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as out:
            for name, url in sources.items():
                print(name, flush=True)
                try:
                    if cached_only and not (root / (name + ".json")).is_file():
                        raise ValueError("No cached source metadata")
                    meta, path = stage(root, name, url)
                    if meta["sha256"] in seen:
                        print("  duplicate document")
                        continue
                    flags = []
                    rows = list(leads(path, meta, flags, tessdata))
                    issues.extend(dict(source=name, **flag) for flag in flags)
                    seen.add(meta["sha256"])
                    for row in rows:
                        out.write(json.dumps(dict(source=name, **row), ensure_ascii=False) + "\n")
                    print(f"  {meta['pages']} pages, {len(rows)} review leads, {len(flags)} flagged pages", flush=True)
                except (requests.RequestException, OSError, ValueError, RuntimeError,
                        pymupdf.FileDataError, KeyError) as exc:
                    failures.append(name)
                    print(f"  FAILED: {http.redact(exc)}", flush=True)
        temp.replace(queue)
        review.with_suffix(".tmp").write_text(
            "".join(json.dumps(row) + "\n" for row in issues), encoding="utf-8")
        review.with_suffix(".tmp").replace(review)
        print(f"{len(seen)} distinct PDFs. Review only: {queue}")
        if failures:
            print("Incomplete run. Retry the same command:", ", ".join(failures))
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--download", action="store_true", help="Fetch missing PDFs and rebuild the review queue")
    mode.add_argument("--cached-only", action="store_true", help="Rescan cached files without network access")
    parser.add_argument("--tessdata", type=Path, help="Optional local English OCR model directory for flagged pages")
    args = parser.parse_args()
    if args.tessdata and not (args.tessdata / "eng.traineddata").is_file():
        parser.error("Expected eng.traineddata in --tessdata directory")
    if not (args.download or args.cached_only):
        for name, url in SOURCES.items():
            print(name, url)
        return
    raise SystemExit(run(ROOT, SOURCES, cached_only=args.cached_only, tessdata=args.tessdata))


if __name__ == "__main__":
    main()
