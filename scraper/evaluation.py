"""extraction evaluation: additive backfill and conservative numeric evidence selection."""
import json
import re
from collections import Counter
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageOps

from . import recovery as r, recovery_audit as audit
from .extraction_audit import cells, require

p = r.p
OUT = p.ROOT / "evaluation-v1"
AMOUNT = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{2})*,[0-9]{2,3})(?:\.[0-9]+)?%?")


def select(c):
    """Return a provisional transcription, never a financial approval."""
    value = c["enlarged"]
    if not AMOUNT.fullmatch(value):
        return "", "format"
    readings = [c["whole"], c["unscaled"], value]
    if c["native"] and c["native"] != [value]:
        return "", "native_conflict"
    if all(s == value for s in readings):
        return value, "consistent"
    if not c["native"]:
        return "", "no_native_support"
    if any(re.search(r"[()+−%-]", s) for s in readings):
        return "", "sensitive"
    if any(s.rstrip("|]") != value for s in readings[:2]):
        return "", "unresolved"
    return value, "native_border"


def backfill(results):
    import tesserocr as tess

    groups = p.sources()
    sheet = Image.new("RGB", (990, 770), "white")
    draw = ImageDraw.Draw(sheet)
    extra = []
    for key, a in results.items():
        if "crop_limit" not in a["review"]:
            continue
        h, n = key.split("-")
        require(a["cw"] == 0 and len(a["cells"]) == 120, key)
        with pymupdf.open(stream=p.source_bytes(h, groups[h][0]), filetype="pdf") as doc:
            page = doc[int(n)-1]
            pix = page.get_pixmap(dpi=200)
            require(p.sha(pix.tobytes("png")) == a["png_sha"], key)
            im = Image.frombytes("RGB", tuple(a["size"]), pix.samples)
            tokens = list(r.native_numbers(page, *im.size))
        windows = list(r.numeric_windows(a["words"], *im.size))
        windows.sort(key=lambda pair: ("%" not in pair[0]["text"], pair[0]["confidence"]))
        with tess.PyTessBaseAPI(path=str(p.MODELS.resolve()), lang="eng",
                               psm=tess.PSM.SINGLE_LINE) as api:
            for word, box in windows[120:]:
                i = len(extra)
                x, y = i % 3 * 330, i // 3 * 110
                thumb = ImageOps.contain(im.crop(box), (280, 100))
                sheet.paste(thumb, (x+42,y))
                draw.text((x+5,y+20), str(i+1), fill="black")
                api.SetImage(r.clean_crop(im, box))
                enlarged = api.GetUTF8Text().strip()
                api.SetImage(ImageOps.expand(im.crop(box), 10, "white"))
                raw = api.GetUTF8Text().strip()
                l,t,u,b = box
                native = [s for s,cx,cy in tokens if l <= cx <= u and t <= cy <= b]
                whole = word["text"]
                crop = raw if "%" in whole else enlarged
                status = r.compare(whole, crop)
                if raw != enlarged or (native and native != [crop]):
                    status = "disagreement"
                c = dict(original_box=box, whole=whole, native=native, enlarged=enlarged,
                         unscaled=raw, crop=crop, status=status)
                a["cells"].append(c)
                extra.append(dict(key=key, index=len(a["cells"]), approved=False, **c))
    require(len(extra) == 21 and len({c["key"] for c in extra}) == 4, "backfill")
    sheet.save(OUT / "blind.png")
    return extra


def evaluate(results):
    evidence = []
    for key, a in results.items():
        require(len(a["cells"]) == a.get("windows", 0), key)
        for i, c in enumerate(a["cells"], 1):
            value, reason = select(c)
            evidence.append(dict(key=key, index=i, box=list(c["original_box"]),
                                 status=c["status"], value=value, reason=reason,
                                 approved=False))
    require(len(evidence) == 3819, "inventory")
    labels = p.read(Path("docs/document-extraction/dev-rows.csv"))
    scores = []
    for row in p.read(audit.OUT / "comparison.csv"):
        key = row["key"]
        label, = [l for l in labels if key.startswith(l["prefix"])]
        words = [dict(box=e["box"], text=e["value"]) for e in evidence if e["key"] == key]
        match = list(cells(label, words, results[key]["size"][0]))[int(row["column"])-1]
        scores.append(dict(row, selected=match["actual"]))
    checks = []
    for label in p.read(Path("docs/extraction-evaluation/backfill.csv")):
        e, = [x for x in evidence if x["key"].startswith(label["prefix"])
              and x["index"] == int(label["index"])]
        c = results[e["key"]]["cells"][e["index"]-1]
        checks.append(dict(label, key=e["key"], whole=c["whole"], crop=c["crop"],
                           selected=e["value"]))
    require(len({(x["key"], x["index"]) for x in checks}) == len(checks) == 21
            and all(int(x["index"]) > 120 for x in checks), "backfill labels")
    for name, rows in (("financial",scores), ("backfill_scores",checks)):
        p.save(OUT / (name+".csv"), rows)
        for field in ("whole", "crop", "selected"):
            print(name, field, Counter("skip" if not j[field] else
                  "exact" if j[field] == j["expected"] else "wrong" for j in rows))
    p.save(OUT / "evidence.csv", evidence)
    print(Counter(e["reason"] for e in evidence))
    print("conflicts selected", sum(bool(e["value"]) and e["status"] != "agreement_unverified"
                                   for e in evidence))


def run():
    jobs, results = audit.inspect()
    audit.reconcile(jobs, results)
    audit.score(results)
    OUT.mkdir(exist_ok=True)
    extra = backfill(results)
    with (OUT / "backfill.jsonl").open("w", encoding="utf8") as f:
        for c in extra:
            print(json.dumps(c), file=f)
    evaluate(results)


if __name__ == "__main__":
    with r.FileLock(str(p.ROOT / "writer.lock"), timeout=0):
        run()
