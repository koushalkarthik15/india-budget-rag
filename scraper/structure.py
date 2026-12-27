"""Inspect Office layout and queue development exceptions, separate from test scoring."""
import io
import json
import re
from pathlib import Path
import zipfile
from xml.etree import ElementTree

import openpyxl
from PIL import Image, ImageDraw

from .closure import OUT, p, ev, require


def calculate(sheet, formula):
    if formula == "=195+28+13":
        return 195+28+13
    m = re.fullmatch(r"=C(\d+)-E\1", formula)
    if m:
        a,b = (sheet[col+m[1]].value for col in "CE")
        if all(type(x) in (int,float) for x in (a,b)):
            return a-b
    return None


def office():
    rows, formulas = [], []
    for h, group in p.sources().items():
        f = group[0]
        if f["format"] == "pdf":
            continue
        data = p.source_bytes(h,f)
        if f["format"] == "docx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                root = ElementTree.fromstring(z.read("word/document.xml"))
            for i, table in enumerate(root.findall(".//{*}tbl"),1):
                lines = table.findall("{*}tr")
                cols = len(table.findall("{*}tblGrid/{*}gridCol"))
                widths = [sum(int(span.get(next(k for k in span.attrib if k.endswith("}val"))))
                              if (span := c.find("{*}tcPr/{*}gridSpan")) is not None else 1
                              for c in line.findall("{*}tc")) for line in lines]
                rows.append(dict(key=h,table=i,lines=len(lines),cols=cols,
                                 merges=len(table.findall(".//{*}gridSpan"))+len(table.findall(".//{*}vMerge")),
                                 irregular=sum(w != cols for w in widths)))
            continue
        book = openpyxl.load_workbook(io.BytesIO(data),keep_links=False)
        for ws in book:
            if h.startswith("43819498") and ws.title != "Sheet1 (2)":
                continue
            rows.append(dict(key=h,table=ws.title,lines=ws.max_row,cols=ws.max_column,
                             merges=len(ws.merged_cells.ranges),irregular="not_checked"))
        for c in p.excel(data,h):
            if c["issue"] == "formula_review":
                value = calculate(book[c["sheet"]], c["raw"])
                formulas.append(dict(key=h,sheet=c["sheet"],cell=c["cell"],
                                     matches=value is not None and value == c["cached"]))
        book.close()
    require(len(formulas)==7, "formula count")
    p.save(OUT/"office.csv", rows)
    p.save(OUT/"formula_checks.csv", formulas)


def conflicts():
    evidence = p.read(ev.OUT/"evidence.csv")
    queue = [j for j in evidence if not j["value"]]
    require(len(queue)==882 and len(evidence)==3819, "development inventory")
    labels = p.read(Path("docs/document-extraction/dev-rows.csv"))
    sheet = Image.new("RGB",(640,800),"white")
    draw = ImageDraw.Draw(sheet)
    review = []
    for j in p.read(ev.OUT/"financial.csv"):
        if j["selected"]:
            continue
        key = j["key"]
        label, = [l for l in labels if key.startswith(l["prefix"])]
        with Image.open(p.BASE/(key+".png")) as im:
            scale = im.width/920
            x,y = int(label["x"+j["column"]]),int(label["y"])
            area = tuple(round(v*scale) for v in (x-50,y-17,x+50,y+17))
            candidates = [q for q in queue if q["key"] == key]
            q, = [q for q in candidates for l,t,u,b in [json.loads(q["box"])]
                  if abs((l+u)/2/scale-x)<44 and abs((t+b)/2/scale-y)<=9]
            offset = len(review)*110
            draw.text((5,offset+40),str(len(review)+1),fill="black")
            sheet.paste(im.crop(area).resize((315,107)),(32,offset))
            review.append(q)
    require(len(review)==7,"review regions")
    sheet.save(OUT/"review.png")
    # Visual adjudications apply only to these exact source positions.
    values = p.read(Path("docs/financial-validation/decisions.csv"))
    for item in values:
        q, = [q for q in queue if q["key"].startswith(item["prefix"])
              and q["key"].endswith("-"+item["page"]) and q["index"] == item["index"]]
        require(json.loads(q["box"]) == list(map(int,item["box"].split())), "decision drift")
        require(q in review or item["prefix"] == "6163c1ab", "unexpected decision")
        q["visual_reading"] = item["reading"]
    decided = [q for q in queue if "visual_reading" in q]
    require(len(decided)==8,"visual decisions")
    p.save(OUT/"decisions.csv", decided)
    p.save(OUT/"unresolved.csv", [q for q in queue if "visual_reading" not in q])


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    with ev.r.FileLock(str(p.ROOT/"writer.lock"), timeout=0):
        conflicts()
        office()
