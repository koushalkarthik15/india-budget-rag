"""Verify the bounded Phase 4.3.4 observation panel. No target inference."""
import csv
import json
import re
from decimal import Decimal, ROUND_HALF_UP

import pymupdf
from filelock import FileLock

from acquisition.outcomes import BASE, ROOT, read, require, source

STATES = {"AP":"Andhra Pradesh","TS":"Telangana"}
METRICS = {
    "imr": ("health","infant_mortality","per_1000_live_births","calendar","lower"),
    "dropout": ("education","secondary_dropout","percent","school","lower"),
    "rice": ("agriculture","rice_yield","kg_per_hectare","crop","higher"),
}
HEADERS = {
    "imr":"Infant Mortality Rates (per 1000 live births)",
    "imr_check":"Infant mortality rate 2013 2023 2013 2023 2013 2023",
    "srs21":"Infant Mortality Rate, 2021",
    "srs22":"Infant Mortality Rate, 2022",
    "rice":"Rice Productivity States/UTs Yield (Kg./Ha.)",
    "rice_check":"Rice (Kg/Ha)",
    "dropout":"Primary Upper Primary Secondary "*2+"Primary Upper Primary Secondary",
    "dropout_check":"Primary Upper Primary Secondary "*2+"Primary Upper Primary Secondary",
}


def extract(text, key, state):
    require(HEADERS[key] in text, "Header mismatch: "+key)
    name = STATES[state]
    if key.startswith("rice"):
        text = text.split(HEADERS[key],1)[1].split("All India")[0]
    if key.startswith(("rice","dropout")):
        require("2021-22 2022-23 2023-24" in text, "Year mismatch")
    if key=="imr":
        require("2021 2022 2023" in text,"IMR periods")
    require(text.count(name)==1, f"Ambiguous {key} {name}")
    tokens = text.split(name,1)[1].split()
    if key.startswith("srs"):
        return [tokens[9]]
    if key=="imr_check":
        return [tokens[5 if state=="AP" else 2]]
    if key.startswith("rice"):
        return tokens[5:8] if key=="rice" else tokens[2:5]
    if key.startswith("dropout"):
        return tokens[2:9:3]
    return tokens[:3]


def compare(metric, value, check):
    for number in (value,check):
        require(re.fullmatch(r"\d+(?:\.\d+)?",number),"Missing or invalid observation")
        ceiling = {"imr":1000,"dropout":100,"rice":None}[metric]
        if ceiling:
            require(Decimal(number)<=ceiling,"Rate outside domain")
    expected = Decimal(value)
    if metric=="dropout":
        expected = expected.quantize(Decimal("0.1"),rounding=ROUND_HALF_UP)
    require(expected==Decimal(check), f"{metric}: {value} vs {check}")


def panel():
    refs = {r["id"]:r for r in read(BASE/"sources.csv")}
    texts = {}
    for key in HEADERS:
        ref = refs[key]
        with pymupdf.open(stream=source(ref),filetype="pdf") as pdf:
            texts[key] = " ".join(pdf[int(ref["page"])-1].get_text().split())
    for state in STATES:
        for key,(sector,metric,unit,basis,direction) in METRICS.items():
            values = extract(texts[key],key,state)
            checks = ("srs21","srs22","imr_check") if key=="imr" else (key+"_check",)*3
            for i,(value,other) in enumerate(zip(values,checks,strict=True)):
                require(refs[key]["period_type"]==refs[other]["period_type"]==basis,"Period type")
                period = str(2021+i) if basis=="calendar" else f"{2021+i}-{22+i}"
                check = extract(texts[other],other,state)[0 if key=="imr" else i]
                compare(key,value,check)
                yield dict(state=state,sector=sector,metric=metric,period_type=basis,
                           period=period,unit=unit,value=value,direction=direction,
                           source_id=key,page=refs[key]["page"],check_id=other,
                           check_page=refs[other]["page"],check_value=check,
                           target_status="not_verified",achievement="unknown")


def run():
    with FileLock(str(ROOT/"writer.lock"),timeout=0):
        rows = list(panel())
        require(len(rows)==18,"Outcome inventory")
        tmp = ROOT/"outcomes.tmp"
        with tmp.open("w",encoding="utf8",newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(ROOT/"outcomes.csv")
        tmp.write_text("".join(json.dumps(row)+"\n" for row in rows),encoding="utf8")
        tmp.replace(ROOT/"outcomes.jsonl")
        print("18 source comparisons passed. No target or achievement approved.")


if __name__=="__main__":
    run()
