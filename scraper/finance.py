"""Build the validated financial snapshot offline from immutable RBI sources."""
import csv
import io
import json
import re
import sqlite3
from collections import defaultdict
from decimal import Decimal
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl
from filelock import FileLock

from acquisition.rbi import BASE, ROOT, path_for, read, require, sources, verify

STATES = {"AP":"ANDHRA PRADESH", "TS":"TELANGANA"}
YEARS = ("2021-22","2022-23","2023-24")
ISSUES = ("2023-01-17","2023-12-11","2024-12-19","2026-01-23")
STAGES = {"D":("BE","Budget Estimates"), "E":("RE","Revised Estimates"), "C":("actual","Accounts")}
ITEMS = ("education_group","medical_public_health","family_welfare","agriculture_allied")
SECTORS = {"education_group":ITEMS[:1], "health_family":ITEMS[1:3], "agriculture_allied":ITEMS[3:]}
TITLES = ("1. Education, Sports, Art and Culture", "2. Medical and Public Health",
          "3. Family Welfare", "1. Agriculture and Allied Activities (i to xii)")
CRORE = 10_000_000


def rupees(raw):
    """Reject placeholders, signs and unrecognized grouping rather than guessing."""
    value = str(raw).strip()
    require(re.fullmatch(r"(?:[0-9]+|[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3})(?:\.[0-9]+)?",value),
            f"Invalid lakh amount {raw!r}")
    amount = Decimal(value.replace(",","")) * 100_000
    require(amount == int(amount), "Fractional rupee")
    return int(amount)


def extract(src):
    data = path_for(src).read_bytes()
    verify(data,src)
    book = openpyxl.load_workbook(io.BytesIO(data),keep_links=False)
    try:
        sheet = book[src["sheet"]]
        edition = ISSUES.index(src["issued"])
        revenue = src["appendix"] == "II"
        require(src["appendix"] in ("II","IV"), "Unknown appendix")
        title = "Appendix II : Revenue Expenditure" if revenue else "Appendix IV : Capital Expenditure"
        require(sheet["B2"].value.startswith(title) and sheet["B3"].value.strip()=="(\u20b9 Lakh)"
                and sheet["C4"].value.strip()==STATES[src["state"]], "Unexpected headers "+src["file_id"])
        indices = (10,11,12,23) if revenue else (12,13,14,22)
        for col,(stage,description) in STAGES.items():
            pos = edition - int(stage=="actual")
            if not 0 <= pos < len(YEARS):
                continue
            fy = YEARS[pos]
            header = sheet[col+"5"].value.replace("\u2013","-").strip()
            require(header==f"{fy} ({description})", "Period mismatch: "+header)
            for item,n,label in zip(ITEMS,indices,TITLES,strict=True):
                if not revenue:
                    label = label.replace("xii)", "xi)")
                require(" ".join(sheet[f"B{n}"].value.split())==label, f"{sheet.title} B{n}")
                cell = sheet[f"{col}{n}"]
                yield dict(file_id=src["file_id"],cell=cell.coordinate,state=src["state"],fy=fy,
                           stage=stage,item=item,sector=next(k for k,v in SECTORS.items() if item in v),
                           appendix=src["appendix"],raw=str(cell.value),kind=cell.data_type,
                           inr=rupees(cell.value))
    finally:
        book.close()


def validate(cells, reference, comparisons):
    expected = {(j["file_id"],j["cell"]):j for j in reference}
    require(len(expected)==len(reference)==len(cells)==144,"Cell inventory")
    groups = defaultdict(dict)
    for c in cells:
        key = c["file_id"],c["cell"]
        require(key in expected, f"Duplicate or unknown cell {key}")
        ref = expected.pop(key)
        require(all(c[k]==ref[k] for k in ("stage","fy","item")) and
                c["inr"]==rupees(ref["lakhs"]), f"Cell drift {key}")
        group = groups[c["state"],c["fy"],c["sector"],c["stage"]]
        component = c["appendix"],c["item"]
        require(component not in group, f"Duplicate component {component}")
        group[component] = c
    matrix = {(j["state"],j["fy"],j["sector"]):j for j in comparisons}
    require(len(matrix)==len(comparisons)==18, "Comparison inventory")
    require(set(groups)==set(product(STATES,YEARS,SECTORS,("BE","RE","actual"))),"Financial scope")
    facts = []
    for (state,fy,sector,stage), parts in sorted(groups.items()):
        require(set(parts)==set(product(("II","IV"),SECTORS[sector])), "Missing component")
        ref = matrix[state,fy,sector]
        ids = ref["actual_files" if stage=="actual" else "be_re_files"].split("+")
        require({v["file_id"] for v in parts.values()}==set(ids),"Edition drift")
        value = sum(j["inr"] for j in parts.values())
        crore = Decimal(value)/CRORE
        require(crore==Decimal(ref[f"rbi_{stage.lower()}_cr"]), "RBI mismatch")
        require(round(crore)==int(ref[f"prs_{stage.lower()}_cr"]), "PRS mismatch")
        if stage=="actual":
            diff = crore-Decimal(ref["local_actual_cr"])
            require(abs(diff)<Decimal("0.01") and diff==Decimal(ref["difference_cr"]), "Accounts mismatch")
        facts.append(dict(state=state,fy=fy,sector=sector,stage=stage,inr=value,
                          crore=f"{crore:.3f}",status="validated",lineage=";".join(
                              f"{v['file_id']}:{v['cell']}" for v in parts.values())))
    return facts


def publish(src, cells, facts, folder):
    with TemporaryDirectory(dir=folder) as tmp:
        dest = Path(tmp)
        db = sqlite3.connect(dest/"finance.sqlite")
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(Path(__file__).with_name("finance.sql").read_text())
            for table, rows in (("sources",src),("facts",facts),("components",cells)):
                columns = ",".join(rows[0])
                markers = ",".join("?" for _ in rows[0])
                db.executemany(f"INSERT INTO {table} ({columns}) VALUES ({markers})",
                               [tuple(row.values()) for row in rows])
                with (dest/(table+".csv")).open("w",encoding="utf8",newline="") as f:
                    writer = csv.DictWriter(f,fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
            require(not db.execute("SELECT 1 FROM reconciliation WHERE delta<>0").fetchall(),
                    "SQL reconciliation")
            db.commit()
        finally:
            db.close()
        with (dest/"facts.jsonl").open("w",encoding="utf8") as f:
            for fact in facts:
                print(json.dumps(fact),file=f)
        for name in ("sources.csv","facts.csv","components.csv","facts.jsonl","finance.sqlite"):
            (dest/name).replace(folder/name)


def run():
    with FileLock(str(ROOT/"writer.lock"),timeout=0):
        src = sources()
        cells = [c for s in src for c in extract(s)]
        facts = validate(cells,read(BASE/"cells.csv"),read(BASE/"comparison.csv"))
        publish(src,cells,facts,ROOT)
        print("Validated 16 workbooks, 144 cells, 54 RBI and PRS checks, 18 Finance Accounts checks")


if __name__=="__main__":
    run()
