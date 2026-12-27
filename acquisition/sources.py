"""Deterministic slots keep unavailable publications in the denominator."""

import csv
import re
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup

REGISTRY = Path("docs/source-audit/sources.csv")


def overrides():
    with Path(__file__).with_name("recovery.csv").open(encoding="utf8") as f:
        return {r["slot"]: r["url"] for r in csv.DictReader(f)}


SPLIT = {"karnataka-359:2023-24:II", "karnataka-359:2024-25:II"}


def components(slots):
    for key, row, fy, volume in slots:
        if key in SPLIT:
            for part in ("1", "2"):
                yield f"{key}/part{part}", row, fy, f"{volume}/{part}"
        else:
            yield key, row, fy, volume


def label(text, kind):
    text = text.replace("_", " ")
    match = re.search(rf"\b{kind}[\s.:-]*(II|I|1|2)\b", text, re.I)
    if match:
        return "1" if match[1].upper() in ("1", "I") else "2"
    return ""


def plan():
    with REGISTRY.open(encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            key = row["id"]
            if row["level"] == "official PDF":
                yield key, row, row["period"], "pdf"
            elif key.endswith(("-359", "-358")):
                for year in range(2024, 2020, -1):
                    fy = f"{year}-{year - 1999}"
                    for volume in ["I", "II"] if key.endswith("-359") else ["all"]:
                        yield f"{key}:{fy}:{volume}", row, fy, volume


def account_links(html, index, finance):
    """Use publication headings, not arbitrary years inside a linked filename."""
    soup = BeautifulSoup(html, "html.parser")
    result = {}
    for a in soup.select('a[href*="state_accounts_report"]'):
        heading = (
            a.find_previous(class_="accTrigger") if finance else a.find_previous("h5")
        )
        if not heading:
            continue
        year = re.search(
            r"(202[1-4])\s*[-–]\s*(?:20)?(\d\d)", heading.get_text(" ", strip=True)
        )
        if not year or int(year[2]) != int(year[1]) - 1999:
            continue
        volume = "all"
        if finance:
            li = a.find_parent("li")
            title = li.find("h5") if li else None
            text = title.get_text(" ", strip=True) if title else ""
            filename = unquote(urlsplit(a["href"]).path.split("/")[-1])
            number = label(text, r"vo(?:l(?:ume)?|i)?") or label(
                filename, r"vol(?:ume)?"
            )
            if not number:
                continue
            volume = "I" if number == "1" else "II"
            part = label(text, "part") or label(filename, "part")
            if part:
                volume += "/" + part
        url = urljoin(index, a["href"])
        if urlsplit(url).path.lower().endswith(".pdf"):
            result.setdefault((f"{year[1]}-{year[2]}", volume), set()).add(url)
    return result
