"""Separate coverage evidence queue. Never promotes evidence into processing."""
import argparse
import csv
import hashlib
import re
import zipfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .__main__ import ROOT, acquire, inspect_pdf, legacy, single_writer
from .http import check_url, digest, index_page, redact, retry, transfer

OUT = Path("data/phase2")
AUDIT = Path("data/audits/phase-0.5")
STATES = dict(andhra_pradesh=52, karnataka=61, kerala=53, tamil_nadu=59, telangana=60)
TN_LISTED = "https://nhm.gov.in/New-Update-2024-26/PIP-2024-26/Tamil-Nadu-ROP-2024-26.zip"
TN_PLAN = "https://nhm.gov.in/New-Update-2024-26/PIP-2024-26/Tamil-Nadu-PIP-2024-26.zip"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(path, rows):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def links(source, html):
    for a in BeautifulSoup(html, "html.parser").select("a[href]"):
        url = urljoin(source, a["href"].strip()).split("#")[0]
        u = urlsplit(url)
        if u.hostname != "nhm.gov.in" or not u.path.lower().endswith((".zip", ".pdf")):
            continue
        if re.search(r"20(?:21|22|23|24|25|26)[_-](?:20)?2[2-7]", u.path):
            check_url(url)
            yield url


def discover():
    queue = {}
    for year in range(2025, 2020, -1):
        fy = f"{year}-{year-1999}"
        source = f"https://www.indiabudget.gov.in/budget{fy}/"
        queue[source + f"doc/OutcomeBudgetE{year}_{year+1}.pdf"] = ("union", fy, source)
    errors = []
    for state, code in STATES.items():
        source = f"https://nhm.gov.in/index4.php?lang=1&level=0&linkid={code}&lid={code+13}"
        try:
            html = retry(lambda: index_page(source))
            (OUT / f"{state}-{hashlib.sha256(html).hexdigest()}.html").write_bytes(html)
            found = list(links(source, html))
            if not found:
                raise ValueError("No matching links")
            for url in found:
                queue[url] = (state, "review", source)
            print(state, len(set(found)))
        except Exception as exc:
            errors.append((state, redact(exc)))
    if errors:
        raise SystemExit(f"Queue not replaced: {errors}")
    save(OUT / "queue.csv", [dict(scope=s, fy=y, source=i, url=u)
                             for u, (s, y, i) in queue.items()])


def check_zip(path):
    with zipfile.ZipFile(path) as archive:
        if not any(not item.is_dir() for item in archive.infolist()):
            raise ValueError("Empty archive")


def fetch(url, known):
    # NHM's PIP listing points to an HTTP 404. Keep the actual ROP slot separate.
    if url == TN_LISTED:
        url = TN_PLAN
    if not urlsplit(url).path.lower().endswith(".zip"):
        return acquire("phase2", url, known)
    part = OUT / (hashlib.sha256(url.encode()).hexdigest() + ".part")
    resolved = retry(lambda: transfer(url, part))
    check_zip(part)
    sha = digest(part)
    dest = OUT / (sha + ".zip")
    if not dest.exists():
        part.rename(dest)
    if digest(dest) != sha:
        raise ValueError("Archive hash conflict")
    return resolved, sha, str(dest), ""


def run(verify, limit):
    manifest = OUT / "receipts.csv"
    receipts = {r["url"]: r for r in read(manifest)} if manifest.exists() else {}
    known = legacy()
    count = failures = 0
    for item in read(OUT / "queue.csv"):
        url = item["url"]
        row = receipts.get(url, {})
        if not verify and row.get("status") == "stored":
            continue
        if limit and count >= limit:
            break
        count += 1
        try:
            if verify:
                if not row.get("sha256"):
                    raise ValueError(row.get("error") or "Not acquired")
                path = Path(row["path"])
                if digest(path) != row["sha256"]:
                    raise ValueError("Hash mismatch")
                if path.suffix == ".zip":
                    check_zip(path)
                elif int(row["pages"]) != inspect_pdf(path):
                    raise ValueError("Page count mismatch")
            else:
                resolved, sha, path, pages = fetch(url, known)
                row = dict(item, resolved=resolved, sha256=sha, path=path, pages=pages)
            row.update(status="stored", error="")
        except Exception as exc:
            failures += 1
            row = row or dict(item, resolved="", sha256="", path="", pages="")
            row.update(status="failed", error=redact(exc))
        receipts[url] = row
        save(manifest, list(receipts.values()))
        print(row["status"], url, row["error"], flush=True)
    print("checked", count, "failed", failures)
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["discover", "run", "verify"])
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with single_writer():
        if args.action == "discover":
            return discover()
        return run(args.action == "verify", args.limit)


if __name__ == "__main__":
    raise SystemExit(main())
