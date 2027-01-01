"""Build a separate snapshot from reviewed edition-only extracts and frozen records."""
import csv
import hashlib
import io
import json
from pathlib import Path

import pymupdf

from acquisition.http import digest
from acquisition.text_quality import review_text
from budget_intelligence.editions import snapshot_path
from budget_intelligence.retrieval import CONTRACT, LexicalIndex, verified_text

REVIEW_HASH = "d6919f3fec2deab128f270c7b6c92bcff17abf773f073f2e3d0851015a01fb2f"
PDF_ROOT = Path("data/acquisition/narrative-review")
# Approval is for description of the named edition only. Never for fiscal activity.
APPROVED = {
    "ts-outlook-2022": {61: "Agricultural inputs", 63: "Farm mechanisation",
                        133: "LaQshya maternal and newborn care", 177: "Scholarships"},
    "ts-outlook-2023": {137: "Amma Vodi transport", 165: "Scholarships", 167: "KCR Kit objective"},
    "ap-survey-2021-22": {58: "YSR Free Crop Insurance", 247: "ICDS objectives for children"},
    "ap-survey-2022-23": {58: "YSR Free Crop Insurance", 342: "Monitoring of school dropouts",
                          220: "Vocational Education objectives", 239: "Child Death and Surveillance Review"},
    "ap-survey-2023-24": {83: "Andhra Pradesh Micro Irrigation Project objective",
                          217: "Vocational education objective", 235: "Midwifery programme objective"},
}


def reviewed_passages():
    text = verified_text(CONTRACT / "expansion-decisions.csv", REVIEW_HASH)
    checked = set()
    for r in csv.DictReader(io.StringIO(text)):
        source, page = r["source"], int(r["physical_page"])
        heading = APPROVED.get(source, {}).get(page)
        if not heading:
            continue
        path = PDF_ROOT / (r["sha256"] + ".pdf")
        if source not in checked:
            if digest(path) != r["sha256"]:
                raise ValueError(f"PDF changed: {source}")
            checked.add(source)
        with pymupdf.open(path) as doc:
            original = doc[page - 1]
            if r["extraction"] == "native" and r["candidate_text"] not in review_text(original, None)[0]:
                raise ValueError(f"Text changed: {source} page {page}")
        if (r["visual_excerpt_checked"] != "True" or r["claim_period"]
                or r["extraction"] not in {"native", "visual_transcription"}
                or r["numeric_use"] != "False" or r["achievement_use"] != "False"):
            raise ValueError("Review contract mismatch")
        alias = f"{source}-p{page}"
        outlook = source.startswith("ts-")
        edition = r["publication"]
        title = ("Telangana Socio Economic Outlook " if outlook else "Andhra Pradesh Socio Economic Survey ") + edition
        yield dict(alias=alias, id=alias, state=r["state"], sector=r["sector"], role=r["role"],
                   family="outlook" if outlook else "survey", edition=edition, title=title,
                   publication_year=edition if outlook else None, document_fy=r["document_fy"] or None,
                   claim_period=None, topic=r["topic"], extraction=r["extraction"],
                   context=[title, heading], text=r["candidate_text"], source_sha256=r["sha256"],
                   physical_page=page, printed_page=r["printed_page"], url=r["source_url"],
                   archive_member=None, listing_only=False, numeric_use=False, achievement_use=False)


def build():
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    base = LexicalIndex.frozen(lock)
    passages = list(base.rows.values())
    entries = [dict(alias=k, text=t, citations=[r["alias"] for r in passages if r["canonical_alias"] == k])
               for k, t in zip(base.keys, base.texts, strict=True)]
    groups = {}
    for row in reviewed_passages():
        search_text = row["context"][1] + "\n" + row["text"]
        key = (row["state"], row["sector"], row["role"], search_text)
        if key not in groups:
            groups[key] = dict(alias=row["alias"], text=search_text, citations=[])
            entries.append(groups[key])
        entry = groups[key]
        row["canonical_alias"] = entry["alias"]
        entry["citations"].append(row["alias"])
        passages.append(row)
    index = LexicalIndex(entries, passages)
    if (len(index.rows), len(index.keys)) != (40, 37):
        raise ValueError("Unexpected edition inventory")
    payload = json.dumps(dict(entries=entries, passages=passages, review_hash=REVIEW_HASH),
                         ensure_ascii=False, sort_keys=True).encode()
    fingerprint = hashlib.sha256(payload).hexdigest()
    path = snapshot_path(fingerprint)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        verified_text(path, fingerprint)
    else:
        with path.open("xb") as output:
            output.write(payload)
    print(path)


if __name__ == "__main__":
    build()
