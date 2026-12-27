"""Check completed document extraction jobs; never modify their checkpoints."""
import ast
import json
import re
from collections import Counter
from pathlib import Path
from statistics import mean

from filelock import FileLock
from PIL import Image

from . import document_extraction as p

DEST = p.ROOT / "audit"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def digits(s):
    return re.sub("[^0-9]", "", s)


def cells(label, words, width):
    """Single-review word-centre windows in a 920-pixel-wide reference frame."""
    for i, expected in enumerate(label["values"].split(), 1):
        x, y = int(label[f"x{i}"]), int(label["y"])
        found = []
        for w in words:
            l,t,r,b = w["box"]
            if abs((l+r)*460/width-x) < 44 and abs((t+b)*460/width-y) <= 9:
                found.append(w)
        actual = " ".join(w["text"] for w in sorted(found, key=lambda w:w["box"][0]))
        yield dict(row=label["row"], column=i, expected=expected, actual=actual,
                   exact=expected == actual, digits=digits(expected) == digits(actual))


def records(mode, expected, groups):
    base = p.ROOT / mode
    rows = p.read(base / "report.csv")
    require(Counter(r["key"] for r in rows) == Counter(list(expected)), mode)
    for r in rows:
        key = r["key"]
        h = key.split("-")[0]
        meta = json.loads((base / (key+".json")).read_text())
        version = ast.literal_eval(r["version"])
        require(version == meta["version"] and version["catalog"] == p.CATALOG_SHA
                and version["code"] == p.digest(Path(p.__file__)), key)
        if mode == "ocr":
            for lang in p.LANGS:
                require(version[lang] == p.digest(p.MODELS / (lang+".traineddata")), lang)
        path = Path(r["artifact"])
        require(r["state"] in {"review","staged"} and not r["error"]
                and path.parent == base and str(path) == meta["artifact"]
                and p.digest(path) == r["checksum"] == meta["checksum"], key)
        issues = Counter()
        count = 0
        with path.open(encoding="utf8") as f:
            for line in f:
                obj = json.loads(line)
                require(obj["sha256"] == h and obj["approved"] is False and
                        obj["links"] == [g["link_id"] for g in groups[h]], key)
                if obj["issue"]:
                    issues[obj["issue"]] += 1
                count += 1
                yield key, obj
        require(count == int(r["records"]) == meta["records"] and count > 0 and
                issues == json.loads(r["issues"]) and
                r["state"] == ("review" if issues else "staged"), key)


def audit():
    groups = p.sources()
    require(p.digest(p.BASE / "renders.csv") == p.RENDERS_SHA, "render manifest")
    fixtures = {r["id"]:r for r in p.read(p.BASE / "fixtures.csv") if r["split"] == "dev"}
    renders = {r["id"]:r for r in p.read(p.BASE / "renders.csv")}
    require(len(groups) == 53 and len(fixtures) == 28, "scope")
    native, pages, office, checks = {}, [], [], []
    seen = Counter()
    for h, obj in records("native", groups, groups):
        row = groups[h][0]
        seen[h] += 1
        if row["format"] != "pdf":
            if row["format"] == "xlsx":
                from openpyxl.utils.cell import coordinate_to_tuple
                require(p.allowed_cell(h,*coordinate_to_tuple(obj["cell"])), h)
            if obj["issue"] == "formula_review":
                office.append(dict(key=h, sheet=obj["sheet"], cell=obj["cell"],
                                   cache_present=obj["cached"] is not None))
            continue
        n = obj["page"]
        if row["family"] == "parliamentary_reply":
            require(n == {"education":2,"health":6+seen[h],"agriculture":5}[row["sector"]],h)
        else:
            require(n == seen[h], h)
        text = " ".join(b["text"] for b in obj["blocks"])
        key = f"{h}-{n}"
        if key in fixtures:
            native[key] = text
        pages.append(dict(key=key, scope=row["state"] if len(groups[h])==1 else "shared",
                          family=row["family"], page=n, issue=obj["issue"] or "unflagged",
                          chars=len(text.strip()), numbers=len(re.findall(r"\d[\d,]*\.\d\d",text))))
    for h, links in groups.items():
        r = links[0]
        data = p.source_bytes(h,r)
        if r["format"] == "pdf":
            with p.pymupdf.open(stream=data,filetype="pdf") as doc:
                total = len(doc)
            if r["family"] == "parliamentary_reply":
                total = 4 if r["sector"] == "health" else 1
            require(total == seen[h], h)
    scores = []
    labels = p.read(Path("docs/document-extraction/dev-rows.csv"))
    for key, obj in records("ocr", fixtures, groups):
        f = fixtures[key]
        path = p.BASE / (key+".png")
        require(p.digest(path) == renders[key]["png_sha"] and obj["page"] == int(f["page"]), key)
        with Image.open(path) as im:
            width,height = im.size
        words = obj["words"]
        require(bool(words) and obj["text"].strip(), key)
        for w in words:
            x,y,u,v = w["box"]
            require(0 <= x < u <= width and 0 <= y < v <= height, key)
        if f["task"] == "financial_check":
            label, = [l for l in labels if key.startswith(l["prefix"])]
            for c in cells(label,words,width):
                c.update(key=key,native_present=c["expected"] in native[key].split())
                scores.append(c)
        checks.append(dict(key=key,task=f["task"],words=len(words),
                           confidence=round(mean(w["confidence"] for w in words),2),
                           low=sum(w["confidence"]<70 for w in words),
                           telugu=len(re.findall("[\u0c00-\u0c7f]", obj["text"])),
                           native_chars=len(native[key].strip())))
    require(len(checks)==28 and len(scores)==48, "benchmark")
    DEST.mkdir(exist_ok=True)
    for name, rows in [("pages",pages),("ocr",checks),("cells",scores),("formulas",office)]:
        p.save(DEST / (name+".csv"),rows)
    print(len(pages),Counter(r["issue"] for r in pages))
    print("OCR words",sum(r["words"] for r in checks),"low",sum(r["low"] for r in checks))
    print({k:sum(r[k] for r in scores) for k in ("exact","digits","native_present")})


if __name__ == "__main__":
    with FileLock(str(p.ROOT / "writer.lock"), timeout=0):
        audit()
