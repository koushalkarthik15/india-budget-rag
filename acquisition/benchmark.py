"""Offline coverage crosswalk and reproducible physical-page review set."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

import pymupdf

from .evidence_queue import AUDIT, OUT, ROOT, STATES, digest, read, save

SCRIPTS = {"en": "[A-Za-z]", "hi": "[\\u0900-\\u097f]", "ta": "[\\u0b80-\\u0bff]",
           "te": "[\\u0c00-\\u0c7f]", "kn": "[\\u0c80-\\u0cff]", "ml": "[\\u0d00-\\u0d7f]"}


def accounts(state, fy, slots):
    prefix = state.replace("_", "-")
    expected = [f"{prefix}-358:{fy}:all", f"{prefix}-359:{fy}:I"]
    second = f"{prefix}-359:{fy}:II"
    if state == "karnataka" and fy in ("2023-24", "2024-25"):
        expected.extend([second + "/part1", second + "/part2"])
    else:
        expected.append(second)
    return set(expected) - slots


def coverage(components):
    sectors = read(AUDIT / "sector_matrix.csv")
    rows = []
    for state in [*STATES, "union"]:
        for year in range(2021, 2027):
            fy = f"{year}-{year-1999}"
            missing = accounts(state, fy, components.keys())
            status = "outside baseline" if state == "union" or year > 2024 else (
                ";".join(sorted(missing)) or "all parts recorded")
            row = dict(state=state, fy=fy, accounts=status)
            for r in sectors:
                if (r["state"], r["fy"]) == (state, fy):
                    row[r["sector"]] = r["basis"] if r["paths"] else "unmatched"
            rows.append(row)
    save(OUT / "coverage.csv", rows)
    print(Counter(r["accounts"] for r in rows))


def fixtures(components):
    selected = {}

    def add(r, page, task):
        sha = r["sha256"]
        key = f"{sha}-{page}"
        selected[key] = dict(id=key, sha256=sha, path=r["path"], page=page,
                             split="test" if int(sha[:2], 16) < 85 else "dev", task=task)

    candidates = {lang: [] for lang in SCRIPTS}
    recent = {row["path"] for row in read(AUDIT / "inventory.csv")
              if row["fy_start"] in {str(y) for y in range(2021, 2027)}}
    with (AUDIT / "samples.jsonl").open(encoding="utf8") as f:
        for line in f:
            r = json.loads(line)
            if not r["path"].startswith("downloads/") or not r.get("sha256"):
                continue
            if "Volume-VII-1-0b27dae0e410" in r["path"]:
                add(r, 60, "target_table")
            if "Press_Note_Kannada" in r["path"]:
                add(r, 1, "kn_font_check")
            if r["path"] not in recent:
                continue
            for page, text in zip(r.get("sample", []), r.get("texts", [])):
                for lang, pattern in SCRIPTS.items():
                    n = len(re.findall(pattern, text))
                    if n >= 80:
                        candidates[lang].append((n, r, page))
    for lang, items in candidates.items():
        used = set()
        for _, r, page in sorted(items, key=lambda t: -t[0]):
            if r["sha256"] not in used and f"{r['sha256']}-{page}" not in selected:
                add(r, page, lang)
                used.add(r["sha256"])
            if len(used) == 6:
                break
        print(lang, len(used))
    for page in (391, 776):
        add(components["karnataka-359:2024-25:II/part2"], page, "rotation_table")
    add(components["tamil-nadu-358:2023-24:all"], 10, "scan_check")
    save(OUT / "fixtures.csv", list(selected.values()))


def render():
    for r in read(OUT / "fixtures.csv"):
        path = Path(r["path"])
        if digest(path) != r["sha256"]:
            raise ValueError(f"Changed input: {path}")
        with pymupdf.open(path) as doc:
            page = doc[int(r["page"]) - 1]
            page.get_pixmap(dpi=200).save(str(OUT / (r["id"] + ".png")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--render", action="store_true")
    OUT.mkdir(exist_ok=True, parents=True)
    if parser.parse_args().render:
        render()
    else:
        verified = {r["slot"]: r for r in read(ROOT / "components.csv") if r["status"] == "verified"}
        coverage(verified)
        fixtures(verified)
