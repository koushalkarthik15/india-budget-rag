"""MVP extraction staging. Never promote raw text, OCR, or financial facts."""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import uuid
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
import pymupdf
from defusedxml import ElementTree
from filelock import FileLock
from PIL import Image

from acquisition.mvp import BASE, signature
from acquisition.evidence_queue import OUT, digest, read, save
from acquisition.readiness import load_member, sha

ROOT = Path("data/phase4")
MODELS = ROOT / "tessdata"
CATALOG = OUT / "catalog-v2/catalog.jsonl"
CATALOG_SHA = "6c65e750d0b28bcd38e03bab2995364dc95a7caf925aa0b903672e0c567016cd"
RENDERS_SHA = "bb4ec8aed89adc08bcbfe52fa261a204f6221916753cde6ab57cb7fe0c9cd4ff"
LANGS = {"eng": "bbef4675053b5b468cdb477053e28b1c698ba08e",
         "tel": "ee8a33b0f658fc75b8cbfe8c10413eac4f41e6ad"}


def models(download=False):
    import requests
    import tesserocr

    MODELS.mkdir(exist_ok=True, parents=True)
    versions = {"engine": tesserocr.tesseract_version().splitlines()[0]}
    for lang, expected in LANGS.items():
        path = MODELS / f"{lang}.traineddata"
        if not path.exists() and download:
            url = f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/{path.name}"
            response = requests.get(url, timeout=(15, 90))
            response.raise_for_status()
            data = response.content
        else:
            data = path.read_bytes()
        blob = f"blob {len(data)}\0".encode() + data
        if hashlib.sha1(blob).hexdigest() != expected:
            raise ValueError(f"Unexpected model: {path}")
        if not path.exists():
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
        versions[lang] = sha(data)
    return versions


def sources():
    if digest(CATALOG) != CATALOG_SHA or signature() != json.loads((BASE / "lock.json").read_text()):
        raise ValueError("Catalog or MVP lock drift")
    groups = defaultdict(list)
    for line in CATALOG.read_text(encoding="utf8").splitlines():
        r = json.loads(line)
        groups[r["sha256"]].append(r)
    return groups


def source_bytes(h, row):
    r = row["raw"]
    path = Path(r["path"])
    if r["member"]:
        if digest(path) != r["root"]:
            raise ValueError("Archive changed")
        return load_member(path, r["member"], r["parent"], h)
    data = path.read_bytes()
    if sha(data) != h:
        raise ValueError("Source changed")
    return data


def issue(text, has_ink):
    compact = "".join(text.split())
    if not compact:
        return "image_review" if has_ink else "blank_candidate"
    bad = sum(unicodedata.category(ch) in {"Co", "Cc"} or ch == "\ufffd" for ch in compact)
    if bad * 100 >= len(compact) or re.search(r"\b(?:6RFLDO|5HYHQXH|6WDWHPHQW|([A-Z])\1{9})", text):
        return "encoding_review"
    return "sparse_review" if len(compact) < 80 else ""


def pdf(data, row):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if not doc.is_pdf or doc.needs_pass or doc.is_repaired or not len(doc):
            raise ValueError("Unexpected PDF structure")
        pages = range(1, len(doc)+1)
        if row["family"] == "parliamentary_reply":
            pages = {"health": [7,8,9,10], "education": [2], "agriculture": [5]}[row["sector"]]
        for n in pages:
            page = doc[n-1]
            blocks = [dict(box=list(b[:4]), text=b[4]) for b in page.get_text("blocks") if b[6] == 0]
            text = "".join(b["text"] for b in blocks)
            ink = False
            if not text.strip():
                preview = page.get_pixmap(matrix=pymupdf.Matrix(.25,.25), colorspace=pymupdf.csGRAY)
                ink = min(preview.samples, default=255) < 220
            flag = issue(text, ink)
            if row["sha256"].startswith("d973cb32") and n == 1:
                flag = "encoding_review"
            yield dict(page=n, width=page.rect.width, height=page.rect.height,
                       rotation=page.rotation, blocks=blocks, issue=flag)


def allowed_cell(h, row, col):
    if h.startswith("43819498"):
        return 3 <= row <= 6 and (2 <= col <= 10 or col == 13)
    if h.startswith("9d5c1b2e"):
        return col in (1,2,3,6,7)
    raise ValueError("No reviewed workbook selection")


def excel(data, h):
    book, values = [openpyxl.load_workbook(io.BytesIO(data), read_only=True,
                    data_only=mode, keep_links=False) for mode in (False, True)]
    try:
        for sheet in book:
            if h.startswith("43819498") and sheet.title != "Sheet1 (2)":
                continue
            limits = dict(max_col=13, max_row=6) if h.startswith("43819498") else dict(max_col=7)
            for i, (line, cached) in enumerate(zip(sheet.iter_rows(**limits),
                    values[sheet.title].iter_rows(**limits), strict=True), 1):
                for j, cell in enumerate(line, 1):
                    if not allowed_cell(h,i,j) or cell.value is None:
                        continue
                    formula = cell.data_type == "f"
                    yield dict(sheet=sheet.title, visibility=sheet.sheet_state, cell=cell.coordinate,
                               raw=cell.value, number_format=cell.number_format,
                               cached=cached[j-1].value if formula else None,
                               issue="formula_review" if formula else "cell_error" if cell.data_type == "e" else "")
    finally:
        book.close()
        values.close()


def word(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        body = ElementTree.fromstring(z.read("word/document.xml")).find("{*}body")
    for i, item in enumerate(body, 1):
        if item.tag.endswith("}tbl"):
            for j, tr in enumerate(item.findall("{*}tr"), 1):
                for k, cell in enumerate(tr.findall("{*}tc"), 1):
                    yield dict(body=i, row=j, cell=k, text="\n".join(
                        "".join(t.text or "" for t in p.findall(".//{*}t"))
                        for p in cell.findall(".//{*}p")), issue="table_review")
        elif item.tag.endswith("}p"):
            text = "".join(t.text or "" for t in item.findall(".//{*}t"))
            if text.strip():
                yield dict(body=i, text=text, issue="")


def native(h, row):
    data = source_bytes(h, row)
    if row["format"] == "pdf":
        return pdf(data, row)
    if row["format"] == "xlsx":
        return excel(data, h)
    if row["format"] == "docx":
        return word(data)
    raise ValueError("Unsupported format")


def ocr(fixture):
    import tesserocr
    key = fixture["id"]
    with Image.open(BASE / (key + ".png")) as image:
        # This pilot only uses development images, never held-out annotations.
        lang = "eng" if fixture["task"] == "scan_check" else "eng+tel"
        with tesserocr.PyTessBaseAPI(path=str(MODELS.resolve()), lang=lang) as api:
            api.SetImage(image)
            api.SetSourceResolution(200)
            text = api.GetUTF8Text()
            boxes = []
            it = api.GetIterator()
            level = tesserocr.RIL.WORD
            if it:
                for token in tesserocr.iterate_level(it, level):
                    if token.BoundingBox(level):
                        boxes.append(dict(box=token.BoundingBox(level), text=token.GetUTF8Text(level),
                                          confidence=token.Confidence(level)))
            yield dict(page=int(fixture["page"]), text=text, words=boxes, language=lang,
                       issue="ocr_review" if text.strip() else "empty_ocr")


def worker(mode, key, temp):
    h = key.split("-")[0]
    rows = sources()[h]
    if mode == "native":
        records = native(h, rows[0])
    else:
        fixture, = [p for p in read(BASE / "fixtures.csv") if p["id"] == key and p["split"] == "dev"]
        records = ocr(fixture)
    counts = Counter()
    with temp.open("x", encoding="utf8") as f:
        for r in records:
            counts[r["issue"] or "native"] += 1
            r.update(sha256=h, links=[x["link_id"] for x in rows], approved=False)
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    if not counts:
        raise ValueError("No records produced")
    print(json.dumps(counts))


def run(mode, limit, timeout):
    groups = sources()
    dest = ROOT / mode
    dest.mkdir(exist_ok=True)
    version = dict(code=digest(Path(__file__)), catalog=CATALOG_SHA,
                   pdf=pymupdf.VersionBind, excel=openpyxl.__version__)
    if mode == "ocr":
        version.update(models())
        if digest(BASE / "renders.csv") != RENDERS_SHA:
            raise ValueError("Render manifest changed")
        images = {r["id"]:r["png_sha"] for r in read(BASE / "renders.csv")}
        jobs = [r["id"] for r in read(BASE / "fixtures.csv") if r["split"] == "dev"]
    else:
        jobs = sorted(groups, key=lambda h: (groups[h][0]["format"] == "pdf",
                      groups[h][0]["family"] != "parliamentary_reply", h))
    report = []
    for key in jobs[:limit]:
        started = time.monotonic()
        h = key.split("-")[0]
        marker = dest / (key + ".json")
        attempt = uuid.uuid4().hex
        artifact = dest / f"{key}-{attempt}.jsonl"
        temp = artifact.with_suffix(".part")
        item = dict(key=key, state="failed", records=0, issues="", artifact="", checksum="", error="")
        try:
            if mode == "ocr":
                if digest(BASE / (key+".png")) != images[key]:
                    raise ValueError("PNG drift")
            elif digest(Path(groups[h][0]["raw"]["path"])) != groups[h][0]["raw"]["root"]:
                raise ValueError("Source drift")
            old = json.loads(marker.read_text()) if marker.exists() else {}
            if (old.get("version") == version and Path(old["artifact"]).is_file()
                    and digest(Path(old["artifact"])) == old["checksum"]):
                item = old
            else:
                result = subprocess.run([sys.executable,"-B","-m","scraper.document_extraction",mode,
                    "--worker", key, str(temp)], timeout=timeout, capture_output=True,
                    text=True, errors="replace", env=dict(os.environ, OMP_THREAD_LIMIT="1"))
                if result.returncode:
                    raise RuntimeError(result.stderr[-600:] or f"Worker exit {result.returncode}")
                counts = json.loads(result.stdout.strip().splitlines()[-1])
                total = sum(counts.values())
                counts.pop("native", None)
                temp.rename(artifact)
                item.update(state="review" if counts else "staged", records=total,
                            issues=json.dumps(counts), artifact=str(artifact), checksum=digest(artifact))
        except Exception as exc:
            item["error"] = str(exc)[:650]
        item.update(version=version, seconds=round(time.monotonic()-started,2))
        if item["state"] != "failed":
            tmp = marker.with_suffix(".tmp")
            tmp.write_text(json.dumps(item))
            tmp.replace(marker)
        with (dest / "history.jsonl").open("a",encoding="utf8") as log:
            log.write(json.dumps(item)+"\n")
        report.append(item)
        save(dest / "report.csv", report)
        print(len(report), key[:12], item["state"], item["records"], flush=True)
    return int(any(r["state"] == "failed" for r in report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["setup","native","ocr"])
    parser.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    if args.worker:
        worker(args.mode, args.worker[0], Path(args.worker[1]))
    else:
        ROOT.mkdir(exist_ok=True, parents=True)
        with FileLock(str(ROOT / "writer.lock"), timeout=0):
            if args.mode == "setup":
                print(models(True))
            else:
                raise SystemExit(run(args.mode, args.limit, args.timeout))
