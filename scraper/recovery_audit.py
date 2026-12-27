"""Independent ocr recovery reconciliation; never promote OCR candidates."""
import json
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

from . import recovery as r
from .extraction_audit import cells, require

p = r.p
OUT = p.ROOT / "recovery-audit"


def inspect():
    OUT.mkdir(exist_ok=True)
    groups = p.sources()
    fixtures = p.read(p.BASE / "fixtures.csv")
    require(p.digest(r.AUDIT) == r.AUDIT_SHA, "routing input")
    selected = [dict(j, selected="True") for j in r.select(p.read(r.AUDIT), fixtures)
                if j["selected"]]
    jobs = p.read(r.ROOT / "queue.csv")
    require(len(jobs) == len(selected) == 93 and all(j in selected for j in jobs), "queue")
    keys = {j["key"] for j in jobs}
    require(len(keys) == 93 and keys == {f.stem for f in r.ROOT.glob("*.json")}, "inventory")
    native = {j["key"]: j for j in p.read(p.ROOT / "native/report.csv")}
    version = dict(code=p.digest(Path(r.__file__)), catalog=p.CATALOG_SHA, cap=120,
                   models=p.models(), renderer=pymupdf.VersionBind)
    pages = defaultdict(list)
    results = {}
    for j in jobs:
        key = j["key"]
        h, n = key.split("-")
        require(n == j["page"] and not any(f["sha256"] == h and f["split"] == "test"
                                           for f in fixtures), key)
        pages[h].append(key)
        results[key] = r.read_result(r.ROOT / (key + ".json"), version)
    sheet = Image.new("RGB", (1200, 1800), "white")
    draw = ImageDraw.Draw(sheet)
    index = 0
    rows = []
    for h, batch in pages.items():
        ref = native[h]
        require(p.digest(Path(ref["artifact"])) == ref["checksum"], h)
        with pymupdf.open(stream=p.source_bytes(h, groups[h][0]), filetype="pdf") as doc:
            for key in batch:
                a = results[key]
                page = doc[int(key.split("-")[1])-1]
                pix = page.get_pixmap(dpi=200)
                w, t = pix.width, pix.height
                require(a["png_sha"] == p.sha(pix.tobytes("png")) and a["size"] == [w,t]
                        and a["native_sha"] == ref["checksum"] and a["native_artifact"] == ref["artifact"]
                        and a["links"] == [i["link_id"] for i in groups[h]], key)
                im = Image.frombytes("RGB", (w,t), pix.samples)
                low = im.convert("L").getextrema()[0]
                cw = a.get("cw", 0)
                require((low >= 245) == ("white_page_check" in a["review"]), key)
                for item in a["words"] + a["cells"]:
                    box = r.original_box(tuple(item["box"]), w, t, cw)
                    x,y,u,v = box
                    require(list(box) == item["original_box"] and 0 <= x < u <= w and 0 <= y < v <= t, key)
                if low < 245 and (a["review"] or cw):
                    thumb = r.rotate(im, cw)
                    thumb.thumbnail((198,235))
                    x,y = index % 6 * 200, index // 6 * 260
                    sheet.paste(thumb, (x,y+18))
                    draw.text((x,y), f"{h[:8]} p{page.number+1} cw{cw}", fill="black")
                    index += 1
                rows.append(dict(key=key, minimum=low, method=a.get("orientation","white"),
                                 skipped=a.get("windows",0)-len(a["cells"])))
    sheet.save(OUT / "contact.jpg", quality=90)
    p.save(OUT / "checks.csv",rows)
    print(len(pages), "sources", index, "thumbnails", Counter(j["method"] for j in rows))
    return jobs, results


def reconcile(jobs, results):
    statuses = Counter()
    report = p.read(r.ROOT / "report.csv")
    with (r.ROOT / "cells.jsonl").open(encoding="utf8") as stream:
        for job, row in zip(jobs, report, strict=True):
            key = job["key"]
            a = results[key]
            crops = a["cells"]
            windows = list(r.numeric_windows(a["words"], *(a["size"][::-1]
                           if a.get("cw") in (90,270) else a["size"])))
            windows.sort(key=lambda pair: ("%" not in pair[0]["text"], pair[0]["confidence"]))
            require(len(windows) == a.get("windows",0), key)
            conflicts = sum(c["status"] != "agreement_unverified" for c in crops)
            require(row == dict(job, state="review", cw=str(a.get("cw","")),
                                review=";".join(a["review"]), words=str(len(a["words"])),
                                crops=str(len(crops)), conflicts=str(conflicts)), key)
            for (word, box), c in zip(windows[:120], crops, strict=True):
                require(list(box) == c["box"] and word["text"] == c["whole"], key)
                require(json.loads(next(stream)) == dict(key=key,scope=job["scope"],
                        reason=job["reason"], **c, approved=False), key)
                statuses[c["status"]] += 1
        require(not stream.read().strip(), "extra crops")
    print(statuses, "pages with conflicts", sum(int(j["conflicts"]) > 0 for j in report))


def score(results):
    labels = p.read(Path("docs/document-extraction/dev-rows.csv"))
    old = p.read(p.ROOT / "audit/cells.csv")
    refs = {j["key"]:j for j in p.read(p.ROOT / "ocr/report.csv")}
    comparisons = []
    for key in sorted({j["key"] for j in old}):
        a = results[key]
        label, = [l for l in labels if key.startswith(l["prefix"])]
        path = Path(refs[key]["artifact"])
        require(p.digest(path) == refs[key]["checksum"] and a["cw"] == 0
                and p.digest(p.BASE / (key+".png")) == a["png_sha"], key)
        methods = {"before": json.loads(path.read_text(encoding="utf8"))["words"],
                   "whole": a["words"]}
        for field in ("unscaled","enlarged","crop","status"):
            methods[field] = [dict(text=c[field],box=c["original_box"]) for c in a["cells"]]
        scores = {name:list(cells(label,words,a["size"][0])) for name,words in methods.items()}
        for i, base in enumerate(scores["before"]):
            prior, = [j for j in old if j["key"] == key and int(j["column"]) == i+1]
            require(all(str(v) == prior[k] for k,v in base.items()), key)
            comparisons.append(dict(key=key,row=base["row"],column=i+1,expected=base["expected"],
                                    **{k:v[i]["actual"] for k,v in scores.items()}))
    require(len(comparisons) == len(old) == 48, "label count")
    p.save(OUT / "comparison.csv", comparisons)
    for method in ("before","whole","unscaled","enlarged","crop"):
        print(method, Counter((j["before"] == j["expected"], j[method] == j["expected"])
                              for j in comparisons))


if __name__ == "__main__":
    with r.FileLock(str(p.ROOT / "writer.lock"),timeout=0):
        queue, payloads = inspect()
        reconcile(queue, payloads)
        score(payloads)
