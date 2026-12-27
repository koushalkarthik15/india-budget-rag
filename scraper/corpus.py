"""Rebuild the narrative corpus allowlist from local originals; never fetch or embed."""
import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import pymupdf
import tiktoken
from filelock import FileLock

from .evidence_validation import CACHE, OUT, normalize, p, require

DOC = Path("docs/narrative-corpus")
DEST = OUT/"corpus-v1"
BASE_SHA = "2aaf234e5c6715fd89e936605d5fa4e8d6ee7630a42800de743b5be5fed29fdb"
SPEECH = {
    "891f9dae": ("2021-22","e49ceb0c8017.pdf","891f9daecf2dda36361678e77b73b71b1939538a6a2eb250f9751900a0ebd222"),
    "88a3a1cf": ("2022-23","85e99bdb4cf7.pdf","88a3a1cf7a02ebfe0225e08f1fb1bb8df12566df28a5f6b2903b9888ab7d77f7"),
}


def speech(prefix, manifest):
    fy, suffix, digest = SPEECH[prefix]
    j, = [j for j in manifest if j["filename"].endswith(suffix)]
    path = Path(j["download_folder"])/j["filename"]
    require(path.resolve().is_relative_to(Path("downloads/telangana").resolve()),"Speech path")
    data = path.read_bytes()
    require(p.sha(data)==digest and j["year"]==fy[:4],"Speech drift")
    return data, dict(source_sha256=digest,state="TS",document_fy=fy,
                      url=quote(j["url"],safe=":/+%"),family="budget_speech")


def excerpt(page, rule):
    lines = [b for b in page.get_text("blocks") if b[6]==0]
    require(rule["printed"] in [s.strip() for s in page.get_text().splitlines()],"Printed label "+rule["id"])
    if rule["start"].isdigit():
        i = int(rule["start"])
        text = normalize(lines[i][4])
        context = [normalize(lines[int(n)][4]) for n in rule["context"].split()]
        if rule["role"]=="programme":
            require("DEMAND" in context[0] and text.startswith("S.H."),"Unexpected scheme")
            context = [context[0][context[0].index({"education":"XII","agriculture":"XXVII",
                                                   "health":"XVI"}[rule["sector"]]):]]
        return text,context,list(lines[i][:4])
    full = normalize(page.get_text())
    require(full.count(rule["start"])==1,"Ambiguous start")
    left = full.index(rule["start"])
    right = full.index(rule["end"],left)+len(rule["end"])
    return full[left:right],[],None


def additions():
    groups = p.sources()
    manifest = p.read(Path("data/manifests/manifest.csv"))
    for rule in p.read(DOC/"selection.csv"):
        prefix = rule["prefix"]
        if prefix in SPEECH:
            data, meta = speech(prefix,manifest)
        else:
            h, = [h for h in groups if h.startswith(prefix)]
            j, = groups[h]
            require(j["sector"] in ("shared",rule["sector"]),prefix)
            data = p.source_bytes(h,j)
            meta = dict(source_sha256=h,state={"telangana":"TS","andhra_pradesh":"AP"}[j["state"]],
                        document_fy=j["document_fy"],url=j["url"],family=j["family"])
        with pymupdf.open(stream=data,filetype="pdf") as doc:
            if prefix in SPEECH:
                require("BUDGET FOR THE YEAR "+meta["document_fy"] in normalize(doc[0].get_text()),prefix)
            n = int(rule["page"])
            text,context,box = excerpt(doc[n-1],rule)
            yield dict(meta,alias=rule["id"],text=text,context=context,box=box,
                       sector=rule["sector"],role=rule["role"],physical_page=n,
                       printed_page=rule["printed"],archive_member="",language="en")


def baseline():
    path = OUT/"passages.jsonl"
    require(p.digest(path)==BASE_SHA and json.loads((OUT/"validation.json").read_text())["passages_sha"]==BASE_SHA,
            "Run scraper.evidence_validation first")
    groups = p.sources()
    for line in path.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        row["family"] = groups[row["source_sha256"]][0]["family"]
        row["alias"] = row["state"]+row["document_fy"][2:4]+row["sector"]
        if row["alias"]=="TS23health":
            row["context"]=["New district hospitals: procurement guidance"]
        if row["role"]=="audit_limit":
            row["role"]="audit"
        elif row["role"]=="guidance":
            row["role"]="policy"
        elif row["sector"]=="education" or (row["sector"]=="agriculture" and row["physical_page"]!=8):
            row["role"]="programme"
        if row["alias"]=="AP22agriculture":
            row["role"]="programme"
        yield row


def build():
    require(p.digest(CACHE)=="223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7","Cache")
    os.environ["TIKTOKEN_CACHE_DIR"]=str(CACHE.parent.resolve())
    enc = tiktoken.get_encoding("cl100k_base")
    records = {}
    seen = {}
    for row in [*baseline(),*additions()]:
        alias = row["alias"]
        body = "\n".join(row["context"]+[row["text"]])
        require(row["url"].startswith("https://") and not re.search(r"[\ue000-\uf8ff\ufffd]",body),alias)
        norm = " ".join(re.findall(r"\w+",body.casefold()))
        require(norm and alias not in records, "Duplicate "+alias)
        row["canonical_alias"] = seen.setdefault((row["state"],row["sector"],row["role"],norm),alias)
        count = len(enc.encode(body))
        require(0<count<=384,alias)
        digest = p.sha(body.encode())
        identity = f"{row['source_sha256']}:{row['physical_page']}:{row['role']}:{digest}"
        row.update(id=p.sha(identity.encode()),content_sha256=digest,tokens=count,
                   tokenizer="cl100k_base",version=tiktoken.__version__,numeric_use=False,
                   achievement_use=False,listing_only=row["family"]=="budget_estimates")
        records[alias]=row
    return records


def validate_questions(records, questions):
    require(len({q["question"] for q in questions})==len(questions),"Duplicate questions")
    cited = set()
    for q in questions:
        require(None not in q and q["question"].strip() and q["expected"].strip(),"Blank question")
        if q["route"]=="retrieve":
            r = records[q["alias"]]
            require(all(q[k]==r[k] for k in ("role","state","sector","document_fy")),q["alias"])
            cited.add(q["alias"])
        else:
            require(q["route"] in ("abstain","sql","indicator") and not q["alias"],"Negative route")
    require(cited==set(records),"Uncovered passages")


def run(preview=False):
    rows = build()
    data = "".join(json.dumps(rows[k],sort_keys=True)+"\n" for k in sorted(rows)).encode()
    summary = dict(sha256=p.sha(data),roles=dict(Counter(j["role"] for j in rows.values())),
                   count=len(rows),canonical=len({j["canonical_alias"] for j in rows.values()}),
                   sources=len({j["source_sha256"] for j in rows.values()}),
                   max_tokens=max(j["tokens"] for j in rows.values()))
    questions = p.read(DOC/"questions.csv")
    validate_questions(rows,questions)
    summary["questions_sha256"]=p.sha((DOC/"questions.csv").read_bytes().replace(b"\r\n",b"\n"))
    unique = [r for r in rows.values() if r["alias"]==r["canonical_alias"]]
    groups = [dict(alias=r["alias"],text="\n".join(r["context"]+[r["text"]]),
                   citations=sorted(k for k,v in rows.items() if v["canonical_alias"]==r["alias"]))
              for r in unique]
    retrieval = "".join(json.dumps(g,sort_keys=True)+"\n" for g in groups).encode()
    summary["retrieval_sha256"] = p.sha(retrieval)
    summary["routes"] = dict(Counter(q["route"] for q in questions))
    summary["coverage"] = len({(r["state"],r["sector"],r["document_fy"]) for r in rows.values()})
    require(summary["coverage"]==18 and len({r["id"] for r in rows.values()})==len(rows),"Scope drift")
    if preview:
        print(json.dumps(summary))
        return
    require(summary==json.loads((DOC/"freeze.json").read_text()),"Frozen corpus drift")
    DEST.mkdir(exist_ok=True)
    temp = DEST/"passages.tmp"
    temp.write_bytes(data)
    temp.replace(DEST/"passages.jsonl")
    temp.write_bytes(retrieval)
    temp.replace(DEST/"retrieval.jsonl")
    print(summary)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview",action="store_true")
    with FileLock(str(p.ROOT/"writer.lock"),timeout=0):
        run(parser.parse_args().preview)
