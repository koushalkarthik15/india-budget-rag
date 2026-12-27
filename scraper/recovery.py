"""ocr recovery: bounded, offline OCR hypotheses. Never overwrite native evidence."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pymupdf
from filelock import FileLock
from PIL import Image, ImageOps

from acquisition.adjudicate import GRANTS, HEADS
from . import document_extraction as p
from .extraction_audit import require

ROOT = p.ROOT / "recovery-v2"
AUDIT = p.ROOT / "audit/pages.csv"
AUDIT_SHA = "a99eb9bfbd92546bff4b166ada58a0ee7627ea7cc839cd67c28aed180d0e893a"
NUMBER = re.compile(r"[+\-−(]?[0-9][0-9,]*(?:\.[0-9]+)?%?\)?")
ROTATIONS = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
             270: Image.Transpose.ROTATE_90}


def original_box(box, width, height, cw):
    x,y,u,v = box
    return {0: box, 90: (y,height-u,v,height-x), 180: (width-u,height-v,width-x,height-y),
            270: (width-v,x,width-y,u)}[cw]


def rotate(im, cw):
    return im.transpose(ROTATIONS[cw]) if cw else im


def orientation(page, image, api):
    """Text runs are unrotated PDF coordinates. Pixmaps include PDF rotation."""
    runs = Counter()
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block.get("lines", []):
            direction = tuple(round(v) for v in line["dir"])
            runs[direction] += 1
    angles = {(1,0):0, (0,-1):90, (-1,0):180, (0,1):270}
    if runs:
        direction, count = runs.most_common(1)[0]
        if direction in angles and count >= max(4, sum(runs.values())*.7):
            return (angles[direction]-page.rotation)%360, "native_direction", {}
    small = image.copy()
    small.thumbnail((1250,1250))
    scores = {}
    for angle in (0,90,270,180):
        api.SetImage(rotate(small,angle))
        text = api.GetUTF8Text()
        scores[angle] = sum(len(s) for s in re.findall(r"[A-Za-z]{3,}|[0-9]{2,}",text)) * api.MeanTextConf()
    best, second = sorted(scores, key=scores.get, reverse=True)[:2]
    if scores[best] < 800 or scores[best] < 1.2*scores[second]:
        return 0, "uncertain", scores
    return best, "ocr_vote", scores


def numeric_windows(words, width, height):
    """Use token geometry, never expected benchmark labels, to propose cell crops."""
    for word in words:
        text = word["text"]
        if not re.search(r"[0-9]",text) or not re.search(r"[.,%]|[0-9]{3}",text):
            continue
        x,y,u,v = word["box"]
        if u-x > width*.28 or v-y > 100 or v-y < 7:
            continue
        yield word, (max(0,x-7),max(0,y-5),min(width,u+7),min(height,v+5))


def clean_crop(image, box):
    gray = np.array(image.crop(box).convert("L"))
    # Remove only long boundary rules. Never strip punctuation from OCR strings.
    for a in (gray, gray.T):
        edges = max(2, min(12, a.shape[1]//6))
        for i in [*range(edges), *range(a.shape[1]-edges,a.shape[1])]:
            if (a[:,i] < 155).mean() > .90:
                a[:,i] = 255
    return ImageOps.expand(Image.fromarray(gray).resize((gray.shape[1]*2,gray.shape[0]*2)), 12, 255)


def page_words(api, image):
    import tesserocr as tess
    api.SetImage(image)
    api.SetSourceResolution(200)
    text = api.GetUTF8Text()
    words = []
    it = api.GetIterator()
    if it:
        for token in tess.iterate_level(it,tess.RIL.WORD):
            box = token.BoundingBox(tess.RIL.WORD)
            if box:
                words.append(dict(text=token.GetUTF8Text(tess.RIL.WORD),box=box,
                                  confidence=token.Confidence(tess.RIL.WORD)))
    return text, words


def native_numbers(page, width, height):
    """Map digital tokens into the original PNG frame without inferring cell ownership."""
    scale = pymupdf.Matrix(width/page.rect.width,height/page.rect.height)
    for x,y,u,v,text,*_ in page.get_text("words"):
        if re.search("[0-9]",text):
            rect = pymupdf.Rect(x,y,u,v) * page.rotation_matrix * scale
            yield text, (rect.x0+rect.x1)/2, (rect.y0+rect.y1)/2


def recover(page, image, lang, cap):
    import tesserocr as tess
    width,height = image.size
    result = dict(size=image.size, dpi=200, language=lang, pdf_rotation=page.rotation,
                  approved=False, cells=[], words=[], text="", review=[])
    if image.convert("L").getextrema()[0] >= 245:
        result["review"].append("white_page_check")
        return result
    with tess.PyTessBaseAPI(path=str(p.MODELS.resolve()),lang=lang) as api:
        cw, method, scores = orientation(page,image,api)
        result.update(cw=cw, orientation=method, votes=scores)
        if method == "uncertain":
            result["review"].append("orientation")
        upright = rotate(image,cw)
        api.ClearAdaptiveClassifier()
        text, words = page_words(api,upright)
    result.update(text=text,words=words)
    if not text.strip() or not words:
        result["review"].append("empty_ocr")
    for w in words:
        w["original_box"] = original_box(w["box"],width,height,cw)
    windows = list(numeric_windows(words,*upright.size))
    windows.sort(key=lambda pair: ("%" not in pair[0]["text"], pair[0]["confidence"]))
    result["windows"] = len(windows)
    if len(windows)>cap:
        result["review"].append("crop_limit")
    tokens = list(native_numbers(page,width,height))
    with tess.PyTessBaseAPI(path=str(p.MODELS.resolve()),lang="eng",psm=tess.PSM.SINGLE_LINE) as api:
        for word, box in windows[:cap]:
            api.SetImage(clean_crop(upright,box))
            enlarged = api.GetUTF8Text().strip()
            enlarged_conf = api.MeanTextConf()
            original = word["text"]
            api.SetImage(ImageOps.expand(upright.crop(box),10,"white"))
            unscaled = api.GetUTF8Text().strip()
            crop = unscaled if "%" in original else enlarged
            raw_box = original_box(box,width,height,cw)
            l,t,r,b = raw_box
            native = [s for s,x,y in tokens if l<=x<=r and t<=y<=b]
            status = compare(original,crop)
            if unscaled != enlarged or (native and native != [crop]):
                status = "disagreement"
            result["cells"].append(dict(box=box,original_box=raw_box, native=native,
                                        whole=original,crop=crop,unscaled=unscaled,enlarged=enlarged,
                                        unscaled_conf=api.MeanTextConf(),enlarged_conf=enlarged_conf,
                                        status=status))
    return result


def compare(original,crop):
    if not crop or not NUMBER.fullmatch(crop) or ("(" in crop) != (")" in crop):
        return "unreadable_or_punctuation"
    if original != crop:
        return "disagreement"
    return "agreement_unverified"


def select(rows,fixtures):
    """Hold out entire test PDFs. Limit recovery to locator leads and dev cases."""
    held = {r["sha256"] for r in fixtures if r["split"]=="test"}
    dev = {r["id"]:r["task"] for r in fixtures if r["split"]=="dev"}
    sampled = set()
    for row in rows:
        key,issue = row["key"],row["issue"]
        h,n = key.split("-")
        n = int(n)
        prefix = h[:8]
        reason = ""
        if h in held:
            reason = "held_out"
        elif key in dev:
            reason = dev[key]
        elif issue in {"blank_candidate","sparse_review"}:
            group = (issue,row["scope"],row["family"])
            if group not in sampled:
                sampled.add(group)
                reason = "triage_sample"
        elif issue in {"encoding_review","image_review"}:
            if prefix in HEADS and n in map(int,HEADS[prefix].split("/")):
                reason = "head_lead"
            elif prefix in GRANTS:
                toc, starts = GRANTS[prefix]
                # Physical offset is a lead, not a confirmed grant-page identity.
                offset = 9 if toc=="4-5" else 10
                if n in [int(i)+offset for i in starts.split("/")] or n in map(int,toc.split("-")):
                    reason = "grant_lead"
            elif row["family"]=="budget_estimates" and n in (11,12,13):
                reason = "budget_detail"
            elif prefix=="6163c1ab" and n in range(6,21):
                reason = "approval_sample"
        if reason or issue != "unflagged":
            yield dict(row,reason=reason or "deferred", selected=bool(reason and reason!="held_out"))


def plan():
    require(p.digest(AUDIT)==AUDIT_SHA, "Audit drift")
    p.sources()
    rows = list(select(p.read(AUDIT),p.read(p.BASE/"fixtures.csv")))
    jobs = [r for r in rows if r["selected"]]
    priority = ["6163c1ab-30","d973cb32-1","ce40160e-55","fd48db7c-10"]
    def order(r):
        short = r["key"][:8]+"-"+r["page"]
        return priority.index(short) if short in priority else len(priority)
    jobs.sort(key=order)
    p.save(ROOT/"routing.csv",rows)
    p.save(ROOT/"queue.csv",jobs)
    print(len(jobs),Counter(r["reason"] for r in jobs))


def worker(key, temp, cap):
    h,n = key.split("-")
    groups = p.sources()
    require(not any(i["sha256"]==h and i["split"]=="test" for i in p.read(p.BASE/"fixtures.csv")),key)
    row = groups[h][0]
    lang = "eng+tel" if row["family"]=="budget_estimates" else "eng"
    with pymupdf.open(stream=p.source_bytes(h,row),filetype="pdf") as doc:
        page = doc[int(n)-1]
        require(page.rect.get_area()*(200/72)**2 < 16000000,"Oversize page")
        pix = page.get_pixmap(dpi=200)
        image = Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
        result = recover(page,image,lang,cap)
        result.update(key=key, links=[r["link_id"] for r in groups[h]], png_sha=p.sha(pix.tobytes("png")))
        temp.write_text(json.dumps(result),encoding="utf8")


def run(args):
    plan()
    version = dict(code=p.digest(Path(__file__)),catalog=p.CATALOG_SHA,cap=args.cap,
                   models=p.models(),renderer=pymupdf.VersionBind)
    queue = p.read(ROOT/"queue.csv")
    native = {r["key"]:r for r in p.read(p.ROOT/"native/report.csv")}
    groups = p.sources()
    checked = set()
    failed = 0
    for i,r in enumerate(queue[:args.limit],1):
        key = r["key"]
        h = key.split("-")[0]
        dest = ROOT/(key+".json")
        start = time.monotonic()
        try:
            if h not in checked:
                source = groups[h][0]["raw"]
                require(p.digest(Path(source["path"]))==source["root"],"Source drift")
                require(p.digest(Path(native[h]["artifact"]))==native[h]["checksum"],"Native drift")
                checked.add(h)
            if dest.exists():
                read_result(dest,version)
                continue
            tmp = dest.with_suffix(".part")
            proc = subprocess.run([sys.executable,"-B","-m","scraper.recovery","worker",
                "--key",key,"--cap",str(args.cap)],timeout=args.timeout,capture_output=True,
                env=dict(os.environ,OMP_THREAD_LIMIT="1"))
            if proc.returncode:
                raise RuntimeError(proc.stderr.decode(errors="replace")[-500:] or "Worker failed")
            result = json.loads(tmp.read_text())
            require(result["key"]==key,key)
            result.update(version=version,native_artifact=native[h]["artifact"],
                          native_sha=native[h]["checksum"],seconds=round(time.monotonic()-start,2))
            tmp.write_text(json.dumps(dict(payload=result,checksum=checksum(result))))
            tmp.replace(dest)
            print(i,len(queue),key[:8],r["page"],result["review"],flush=True)
        except Exception as exc:
            failed += 1
            with (ROOT/"failures.jsonl").open("a") as log:
                log.write(json.dumps(dict(key=key,error=str(exc),time=time.time()))+"\n")
            print("FAILED",key,str(exc),flush=True)
    return failed


def checksum(result):
    return p.sha(json.dumps(result,sort_keys=True).encode())


def read_result(path,version):
    item = json.loads(path.read_text())
    result = item["payload"]
    require(item["checksum"]==checksum(result) and result["version"]==version and
            result["key"]==path.stem and result["approved"] is False,"Checkpoint drift: "+path.name)
    return result


def report(args):
    version = dict(code=p.digest(Path(__file__)),catalog=p.CATALOG_SHA,cap=args.cap,
                   models=p.models(),renderer=pymupdf.VersionBind)
    rows, cells = [], []
    for job in p.read(ROOT/"queue.csv"):
        path = ROOT/(job["key"]+".json")
        row = dict(job,state="pending",cw="",review="",words=0,crops=0,conflicts=0)
        if path.exists():
            result = read_result(path,version)
            for cell in result["cells"]:
                cells.append(dict(key=job["key"],scope=job["scope"],reason=job["reason"],
                                  **cell,approved=False))
            row.update(state="review",cw=result.get("cw",""),review=";".join(result["review"]),
                       words=len(result["words"]),crops=len(result["cells"]),
                       conflicts=sum(c["status"]!="agreement_unverified" for c in result["cells"]))
        rows.append(row)
    p.save(ROOT/"report.csv",rows)
    if cells:
        with (ROOT/"cells.jsonl").open("w",encoding="utf8") as f:
            for cell in cells:
                print(json.dumps(cell,ensure_ascii=False),file=f)
    print(Counter(r["state"] for r in rows),"crops",sum(r["crops"] for r in rows))
    return sum(r["state"]=="pending" for r in rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=["plan","run","report","worker"])
    parser.add_argument("--limit",type=int)
    parser.add_argument("--timeout",type=int,default=240)
    parser.add_argument("--cap",type=int,default=120)
    parser.add_argument("--key",help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.cap <= 0 or args.timeout <= 0 or (args.limit is not None and args.limit <= 0):
        parser.error("limits must be positive")
    ROOT.mkdir(exist_ok=True)
    if args.action=="worker":
        require(bool(re.fullmatch(r"[0-9a-f]{64}-[1-9]\d*",args.key)), "Invalid job")
        worker(args.key,ROOT/(args.key+".part"),args.cap)
    else:
        with FileLock(str(p.ROOT/"writer.lock"),timeout=0):
            if args.action=="plan":
                plan()
            elif args.action=="report":
                raise SystemExit(int(bool(report(args))))
            else:
                failed = run(args)
                pending = report(args)
                raise SystemExit(int(bool(failed or (pending and not args.limit))))
