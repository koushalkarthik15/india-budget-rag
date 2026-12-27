"""annotation: separate page-level financial challenge, no promotion."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

from . import evaluation as ev
from .closure import region
from .evaluation import p, r, require

OUT = p.ROOT / "acceptance-v1"


def select(c, image):
    old, reason = ev.select(c)
    if old:
        return old
    value = c["enlarged"]
    if (reason not in {"sensitive", "unresolved"} or c["native"] != [value]
            or not re.fullmatch(r"[0-9]+(?:,[0-9]{2})*\.[0-9]{2}", value)):
        return ""
    # Only a single trailing border artifact, never a digit or sign correction.
    variants = {value + suffix for suffix in ("", "|", "]", ")", "}")}
    if c["whole"] not in variants or c["unscaled"] not in variants:
        return ""
    x,y,u,v = c["original_box"]
    strip = image.crop((max(x,u-12),max(0,y-6),u,min(image.height,v+6)))
    dark = np.asarray(strip.convert("L")) < 155
    return value if np.any(dark.mean(axis=0) >= .95) else ""


def development():
    rows = []
    for label in p.read(Path("docs/document-extraction/dev-rows.csv")):
        path, = r.ROOT.glob(label["prefix"]+"*-10.json")
        item = json.loads(path.read_text())
        a = item["payload"]
        image = p.BASE/(path.stem+".png")
        require(r.checksum(a)==item["checksum"] and p.digest(image)==a["png_sha"]
                and a["cw"]==0, path.stem)
        with Image.open(image) as im:
            for i, ref in enumerate(label["values"].split(),1):
                x,y = int(label[f"x{i}"]),int(label["y"])
                hits = region(a["cells"],920/im.width,x-44,y-9,x+44,y+9)
                value = select(hits[0],im) if len(hits)==1 else ""
                rows.append(dict(key=path.stem,column=i,ref=ref,value=value))
    require(len(rows)==48,"development count")
    p.save(OUT/"development.csv",rows)
    print(Counter("skip" if not j["value"] else "exact" if j["value"]==j["ref"]
                  else "wrong" for j in rows))


def pages():
    groups = p.sources()
    previous = {j["key"] for j in p.read(r.ROOT/"queue.csv")}
    fixtures = p.read(p.BASE/"fixtures.csv")
    previous.update(j["id"] for j in fixtures)
    for f in fixtures:
        if f["split"]!="dev" or f["task"]!="financial_check":
            continue
        h = f["sha256"]
        key = h+"-14"
        require(key not in previous, key)
        with pymupdf.open(stream=p.source_bytes(h,groups[h][0]),filetype="pdf") as pdf:
            page = pdf[13]
            pix = page.get_pixmap(dpi=200)
            yield key, f["scope"], page, Image.frombytes("RGB",(pix.width,pix.height),pix.samples)


def stamp():
    return {m.__name__:p.digest(Path(m.__file__)) for m in (ev,r)} | {
        "selector":p.digest(Path(__file__)), "models":p.models(), "renderer":pymupdf.VersionBind}


def prepare():
    require(not (OUT/"manifest.json").exists(),"Packet already frozen")
    rows = []
    for key, scope, _, im in pages():
        im.save(OUT/(key+".png"))
        rows.append(dict(key=key,scope=scope,sha=p.digest(OUT/(key+".png")),
                         row="",unit="",periods="",boundaries="",top="",bottom="",
                         a="",b="",c="",d="",reviewer=""))
    require(len(rows)==12 and sorted(Counter(j["scope"] for j in rows).values())==[6,6],"balance")
    p.save(OUT/"template.csv",rows)
    (OUT/"manifest.json").write_text(json.dumps(dict(version=stamp(),rows=rows)))


def validate(row, im):
    edges = list(map(int,row["boundaries"].split()))
    top,bottom = int(row["top"]),int(row["bottom"])
    require(len(edges)==5 and sorted(set(edges))==edges and 0<=edges[0]<edges[-1]<=im.width
            and 0<=top<bottom<=im.height, "Invalid pixel bounds")
    periods = row["periods"].split(";")
    require(all(row[k].strip() for k in ("row","reviewer","unit","periods","a","b","c","d"))
            and len(periods)==4 and all(s.strip() for s in periods), "Missing review")
    return edges,top,bottom


def challenge():
    manifest = json.loads((OUT/"manifest.json").read_text())
    require(manifest["version"]==stamp(),"Policy drift")
    labels = p.read(OUT/"reviewed.csv")
    require(len(labels)==len(manifest["rows"])==12,"Incomplete packet")
    for original, row in zip(manifest["rows"],labels,strict=True):
        require(all(original[k]==row[k] for k in ("key","scope","sha")),"Identity drift")
        path = OUT/(row["key"]+".png")
        require(p.digest(path)==row["sha"],"Image drift")
        with Image.open(path) as im:
            validate(row,im)
    locked = OUT/"locked.json"
    if locked.exists():
        require(json.loads(locked.read_text(encoding="utf8"))==labels, "Locked labels changed")
    else:
        with locked.open("x",encoding="utf8") as lock:
            json.dump(labels,lock,ensure_ascii=False)
    rows = []
    for (key,scope,page,im), row in zip(pages(),labels,strict=True):
        require((key,scope)==(row["key"],row["scope"]),key)
        with Image.open(OUT/(key+".png")) as frozen:
            require(im.size==frozen.size and im.tobytes()==frozen.tobytes(),key)
        edges,top,bottom = validate(row,im)
        result = r.recover(page,im,"eng+tel",120)
        for i, col in enumerate("abcd"):
            hits = region(result["cells"],1,edges[i],top,edges[i+1],bottom)
            value = select(hits[0],im) if len(hits)==1 and result.get("cw")==0 else ""
            rows.append(dict(key=key,scope=scope,column=col,expected=row[col],value=value,
                             matches=len(hits),approved=False))
    p.save(OUT/"scores.csv",rows)
    failed = False
    for group in ("andhra_pradesh","telangana","all"):
        sample = [j for j in rows if group in ("all",j["scope"])]
        emitted = [j for j in sample if j["value"]]
        wrong = sum(j["value"]!=j["expected"] for j in emitted)
        print(group,len(emitted),"/",len(sample),"wrong",wrong)
        failed |= len(emitted)*10 < 9*len(sample) or wrong>0
    print("No release: require independent semantic and language review")
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["development","prepare","challenge"])
    OUT.mkdir(exist_ok=True)
    with r.FileLock(str(p.ROOT/"writer.lock"), timeout=0):
        raise SystemExit({"development":development,"prepare":prepare,
                          "challenge":challenge}[parser.parse_args().action]())
