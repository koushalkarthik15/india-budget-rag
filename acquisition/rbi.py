"""Acquire only the pinned RBI archive. Never replace an existing source."""
import argparse
import csv
import hashlib
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from filelock import FileLock
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE = Path("docs/structured-sources")
ROOT = Path("data/phase4/rbi-v1")
RAW = ROOT / "raw"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def sources():
    rows = read(BASE / "sources.csv")
    require(len(rows) == len({j["sha256"] for j in rows}) == 16, "Source inventory")
    require([j["file_id"] for j in rows] == list(map(str, range(1,17))), "Source IDs")
    for row in rows:
        require(re.fullmatch(r"[a-f0-9]{64}", row["sha256"]), "Invalid digest")
        require(re.fullmatch(r"https://rbidocs\.rbi\.org\.in/rdocs/Publications/DOCs/[\w.]+\.XLSX",
                             row["url"]), "Unexpected RBI URL")
    return rows


def path_for(row):
    return RAW / (row["sha256"] + ".xlsx")


def verify(data, row):
    require(data.startswith(b"PK") and hashlib.sha256(data).hexdigest() == row["sha256"],
            "Unexpected bytes: file " + row["file_id"])


def acquire(row, offline=False):
    path = path_for(row)
    if path.exists() or offline:
        data = path.read_bytes()
        verify(data, row)
    else:
        with requests.Session() as client:
            client.mount("https://", HTTPAdapter(max_retries=Retry(
                total=3, backoff_factor=1, status_forcelist=(429,500,502,503,504))))
            with client.get(row["url"], timeout=(10,30), stream=True, allow_redirects=False) as res:
                require(res.status_code == 200, f"{row['file_id']}: HTTP {res.status_code}")
                data = bytearray()
                for chunk in res.iter_content(65536):
                    data.extend(chunk)
                    require(len(data) <= 5*1024**2, "Workbook exceeds 5 MiB")
        verify(data, row)
        temp = path.with_suffix(".part")
        temp.write_bytes(data)
        temp.replace(path)
    return dict(row, path=str(path), size=len(data),
                verified_utc=datetime.now(timezone.utc).isoformat())


def run(offline):
    RAW.mkdir(parents=True, exist_ok=True)
    with FileLock(str(ROOT/"writer.lock"),timeout=0):
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows = list(pool.map(lambda row: acquire(row,offline), sources()))
        temp = ROOT/"receipts.tmp"
        with temp.open("w", newline="", encoding="utf8") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        temp.replace(ROOT/"receipts.csv")
        logging.info("Verified %d RBI workbooks (%d bytes)",len(rows),sum(j["size"] for j in rows))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    run(parser.parse_args().offline)
