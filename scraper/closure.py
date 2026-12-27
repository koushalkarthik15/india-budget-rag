"""Read-only holdout inputs. Never write development checkpoints."""
import argparse
import json
import unicodedata
import pymupdf
from pathlib import Path
from PIL import Image
from . import evaluation as ev
from .evaluation import p, r, require

OUT = p.ROOT / "closure-v1"


def fixtures():
    for path, sha in [
        (Path(ev.__file__), "25c063ded7bd7e0fa1deae762d2e8c86309491c3756a575953fd43f95dfb3aed"),
        (Path(r.__file__), "9daed0aa3df7ce6acf0dc72b8b94c8dc38202b2d19fe04379fea0d4ecb827c0d"),
        (p.BASE/"fixtures.csv", "bdb1ab4ac6d6d01ed4f1b2bc51da36c1bad2006517742fd75614aefeb4053e19"),
        (p.BASE/"renders.csv", "bb4ec8aed89adc08bcbfe52fa261a204f6221916753cde6ab57cb7fe0c9cd4ff")]:
        require(p.digest(path) == sha, str(path))
    hashes = {j["id"]:j["png_sha"] for j in p.read(p.BASE/"renders.csv")}
    for f in p.read(p.BASE/"fixtures.csv"):
        if f["split"] == "test":
            path = p.BASE / (f["id"]+".png")
            require(p.digest(path) == hashes[f["id"]], str(path))
            yield f, path


def preview():
    for i, (f, path) in enumerate(fixtures()):
        with Image.open(path) as im:
            w = 760 if f["task"] == "financial_check" else 450
            im.resize((w,round(im.height*w/im.width))).save(OUT/f"{i}.png")
            if i in (14,17):
                bounds = (240,125,385,200) if i == 14 else (66,402,140,570)
                crop = im.crop(tuple(round(v*im.width/w) for v in bounds))
                r.rotate(crop,90 if i == 17 else 0).save(OUT/f"detail{i}.png")


def edits(a, b):
    costs = list(range(len(b)+1))
    for i, x in enumerate(a, 1):
        prev, costs = costs, [i]
        for j, y in enumerate(b, 1):
            costs.append(min(prev[j]+1, costs[-1]+1, prev[j-1]+(x != y)))
    return costs[-1]


def region(items, scale, left, top, right, bottom):
    hits = []
    for item in items:
        x,y,u,v = item["original_box"]
        if left <= (x+u)*scale/2 < right and top <= (y+v)*scale/2 < bottom:
            hits.append(item)
    return sorted(hits, key=lambda item:item["box"][0])


def score(i, f, a, labels):
    for row in labels:
        if int(row["page"]) != i:
            continue
        kind = row["kind"]
        money = kind == "money"
        expected = row["expected"].replace("_", ",")
        values = expected.split() if money else [expected]
        left = int(row["left"])
        scale = (760 if money else 450)/a["size"][0]
        for col, (right, ref) in enumerate(zip(map(int,row["right"].split()), values, strict=True),1):
            bounds = scale,left,int(row["top"]),right,int(row["bottom"])
            words = region(a["words"], *bounds)
            actual = " ".join(w["text"] for w in words)
            crop = selected = ""
            if money:
                found = region(a["cells"], *bounds)
                if len(found) == 1:
                    crop = found[0]["crop"]
                    selected = ev.select(found[0])[0]
            norm = lambda s: unicodedata.normalize("NFC"," ".join(s.split()))
            yield dict(key=f["id"], scope=f["scope"], kind=kind, column=col,
                       ref=ref, actual=actual, crop=crop, selected=selected,
                       chars=len(norm(ref)), errors=edits(norm(ref),norm(actual)),
                       cw=a.get("cw",0), flags=";".join(a["review"]), approved=False)
            left = right


def report(rows):
    require(len(rows) == 44, "regions")
    p.save(OUT/"scores.csv", rows)
    corrected = [dict(row) for row in rows]
    scan, = [j for j in corrected if j["key"].startswith("afd3f4ab") and j["key"].endswith("-5")]
    require(scan["ref"] == "885.84", "unexpected scan label")
    scan.update(ref="1,985.84", chars=8, errors=edits("1,985.84",scan["actual"]))
    p.save(OUT/"adjudicated.csv", corrected)
    for kind in ("money","eng","tel","scan"):
        group = [j for j in corrected if j["kind"] == kind]
        print(kind, len(group), "exact", sum(j["ref"]==j["actual"] for j in group),
              "edits", sum(j["errors"] for j in group), "chars", sum(j["chars"] for j in group))
        if kind == "money":
            print("crop exact",sum(j["ref"]==j["crop"] for j in group),
                  "selected",sum(bool(j["selected"]) for j in group),
                  "wrong",sum(bool(j["selected"]) and j["selected"]!=j["ref"] for j in group))
    print("Release blocked: independent sign-off required")


def evaluate(replay=False):
    p.models()
    groups = p.sources()
    source = Path("docs/financial-validation/regions.csv")
    require(p.digest(source) == "3280ce91e19559d416d53f80f8486c1d022ff4fcf7dd969e3492359346415518", "labels")
    labels = p.read(source)
    rows = []
    for i, (f, path) in enumerate(fixtures()):
        h = f["sha256"]
        if replay:
            a = json.loads((OUT/f"{i}.json").read_text())
            rows.extend(score(i,f,a,labels))
            continue
        with pymupdf.open(stream=p.source_bytes(h,groups[h][0]), filetype="pdf") as doc:
            page = doc[int(f["page"])-1]
            require(p.sha(page.get_pixmap(dpi=200).tobytes("png")) == p.digest(path), f["id"])
            with Image.open(path) as im:
                lang = "eng" if f["task"] == "scan_check" else "eng+tel"
                a = r.recover(page, im.convert("RGB"), lang, 120)
        (OUT/f"{i}.json").write_text(json.dumps(a), encoding="utf8")
        rows.extend(score(i,f,a,labels))
        print(i, f["task"], flush=True)
    report(rows)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["preview","evaluate","replay"])
    with r.FileLock(str(p.ROOT/"writer.lock"),timeout=0):
        action = parser.parse_args().action
        if action == "preview":
            preview()
        else:
            evaluate(replay=action == "replay")
