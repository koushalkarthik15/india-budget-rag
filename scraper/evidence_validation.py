"""Offline evidence gate. This module never crawls, embeds or scores targets."""
import json
import os
import sqlite3
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import pymupdf
import tiktoken
from filelock import FileLock

from . import financial_signoff, finance, outcomes, document_extraction as p
from .extraction_audit import require

OUT = Path("data/phase5")
PLAN = Path("docs/evidence-validation/passages.csv")
CACHE = Path(".tokenizer/9b5ad71b2ce5302211f9c61530b329a4922fc6a4")
STATE = {"andhra_pradesh":"AP","telangana":"TS"}
SECTOR = {"education":"education_group","health":"health_family","agriculture":"agriculture_allied"}
ROLE = {"outcome_budget":"policy","nhm_approval":"guidance",
        "nhm_supplement":"guidance","appropriation_accounts":"audit_limit"}


def lookup(db, state, fy, sector, stage):
    """Exact functional scope only. Do not substitute budget for actuals."""
    require(state in STATE.values() and fy in finance.YEARS and sector in SECTOR.values()
            and stage in {"BE","RE","actual"}, "Unsupported financial scope")
    result = db.execute("""SELECT inr,lineage FROM facts
        WHERE state=? AND fy=? AND sector=? AND stage=? AND status='validated'""",
        (state,fy,sector,stage)).fetchall()
    require(len(result)==1,"Ambiguous or missing fact")
    return result[0]


def normalize(text):
    return " ".join(text.split()).rstrip(" \u2022")


def passage(link, plan, record, page, encoder):
    n, i = int(plan["page"]), int(plan["block"])
    h = link["sha256"]
    url = urlsplit(link["url"])
    require(url.scheme=="https" and url.hostname and link["format"]=="pdf",h)
    require(ROLE[link["family"]]==plan["role"] and link["document_fy"] in finance.YEARS
            and plan["sector"] in SECTOR and link["sector"] in ("shared",plan["sector"]),h)
    require(record["page"]==n==page.number+1 and record["sha256"]==h
            and link["link_id"] in record["links"] and not record["issue"],h)
    blocks = [b for b in page.get_text("blocks") if b[6]==0]
    require(i>=0 and record["blocks"][i]==dict(box=list(blocks[i][:4]),text=blocks[i][4]),h)
    if plan["printed"]:
        require(plan["printed"] in page.get_text().splitlines(),"Printed page: "+h)
    text = normalize(blocks[i][4])
    require(text.startswith(plan["anchor"]) and text.isascii() and text.isprintable()
            and p.issue(text,True) in ("","sparse_review"), "Invalid text "+h)
    context = {136:[1,6],276:[1,12]}.get(n,[]) if plan["role"]=="audit_limit" else []
    headings = [normalize(blocks[j][4]) for j in context]
    count = len(encoder.encode("\n".join(headings+[text])))
    require(0<count<=384,"Token overflow")
    content = p.sha(text.encode())
    identity = p.sha(f"phase5-v1:{link['link_id']}:{n}:{i}:{content}".encode())
    require(content==plan["sha256"],"Passage drift "+h)
    return dict(id=identity,content_sha256=content,source_sha256=h,url=link["url"],
                archive_member=link["raw"]["member"],archive_sha256=link["raw"]["root"],
                link_id=link["link_id"],state=STATE[link["state"]],sector=plan["sector"],
                document_fy=link["document_fy"],role=plan["role"],physical_page=n,
                printed_page=plan["printed"] or None,block=i,box=list(blocks[i][:4]),
                context=headings,text=text,language="en",
                tokenizer="cl100k_base",version=tiktoken.__version__,tokens=count,
                numeric_use=False,achievement_use=False)


def narratives(groups):
    require(p.digest(CACHE)=="223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
            "Offline tokenizer missing or changed")
    os.environ["TIKTOKEN_CACHE_DIR"] = str(CACHE.parent.resolve())
    encoder = tiktoken.get_encoding("cl100k_base")
    plan = p.read(PLAN)
    report = {j["key"]:j for j in p.read(p.ROOT/"native/report.csv")}
    require(len(report)==53 and set(report)==set(groups),"Native inventory")
    for h,links in groups.items():
        ref = report[h]
        path = Path(ref["artifact"])
        require(path.parent==p.ROOT/"native" and p.digest(path)==ref["checksum"]
                and ref["state"] in {"review","staged"} and not ref["error"],h)
        selected = [j for j in plan if h.startswith(j["prefix"])]
        if not selected:
            continue
        link, = links
        with pymupdf.open(stream=p.source_bytes(h,link),filetype="pdf") as doc:
            with path.open(encoding="utf8") as stream:
                for line in stream:
                    record = json.loads(line)
                    for j in selected:
                        if record["page"]==int(j["page"]):
                            yield passage(link,j,record,doc[record["page"]-1],encoder)


def run():
    OUT.mkdir(exist_ok=True)
    marker = OUT/"validation.json"
    marker.unlink(missing_ok=True)
    frozen = json.loads(PLAN.with_name("freeze.json").read_text())
    require(len(frozen)==7,"Freeze inventory")
    for path, expected in frozen.items():
        require(p.sha(Path(path).read_bytes().replace(b"\r\n",b"\n"))==expected,"Frozen input drift: "+path)
    financial_signoff.run()
    db = sqlite3.connect((finance.ROOT/"finance.sqlite").resolve().as_uri()+"?mode=ro",uri=True)
    try:
        for s in STATE.values():
            for fy in finance.YEARS:
                for sector in SECTOR.values():
                    for stage in ("BE","RE","actual"):
                        lookup(db,s,fy,sector,stage)
    finally:
        db.close()
    observed = list(outcomes.panel())
    require(len(observed)==18 and observed==p.read(outcomes.BASE/"observations.csv")
            ==p.read(outcomes.ROOT/"outcomes.csv"),"Observation drift")
    require(all(j["achievement"]=="unknown" for j in observed),"Unsupported achievement")
    groups = p.sources()
    rows = list(narratives(groups))
    require(Counter(j["role"] for j in rows)=={"policy":9,"guidance":2,"audit_limit":2},
            "Role inventory")
    require(len(rows)==len(p.read(PLAN))==len({j["content_sha256"] for j in rows})==13,
            "Passage count or duplicate")
    target = OUT/"passages.jsonl"
    target.write_text("".join(json.dumps(j,sort_keys=True)+"\n" for j in rows),encoding="utf8")
    summary = dict(financial=54,observations=len(observed),native_sources=len(groups),
                   roles=Counter(j["role"] for j in rows),max_tokens=max(j["tokens"] for j in rows),
                   plan_sha=p.digest(PLAN),passages_sha=p.digest(target),embedding_authorized=False)
    marker.write_text(json.dumps(summary,indent=2),encoding="utf8")
    print(summary)


if __name__=="__main__":
    with FileLock(str(p.ROOT/"writer.lock"),timeout=0):
        run()
