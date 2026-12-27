"""Packet-specific layout proposals, never OCR predictions or approved labels."""
import re
from functools import lru_cache

import numpy as np
import pymupdf

from .acceptance import p, require

AMOUNT = re.compile(r"(?:[-+−]?[0-9][0-9,]*\.[0-9]{2}|\([0-9][0-9,]*\.[0-9]{2}\))")


def columns(image):
    ink = np.asarray(image.convert("L")) < 190
    xs = np.flatnonzero(ink.mean(axis=0) > .29)
    groups = np.split(xs, np.flatnonzero(np.diff(xs)>1)+1)
    edges = [round(float(g.mean())) for g in groups if len(g)][-5:]
    if len(edges)!=5 or edges[0]<image.width*.4 or edges[-1]<image.width*.85:
        return []
    widths = np.diff(edges)
    return edges if min(widths)>.06*image.width and max(widths)<1.3*min(widths) else []


def propose(image, words, text, page, assisted=False):
    """Words are (center x, center y, text, height) in the original PNG frame."""
    result = {}
    if re.search(r"rupees\s+in\s+lakhs?\b", text, re.I):
        result["unit"] = f"Rupees in Lakhs, physical p{page}"
    years = re.findall(r"\b20\d\d-\d\d\b",text)[:4]
    if len(years)==4 and years[1]==years[2] and all(
            re.search(token,text,re.I) for token in ("Accounts","Budget","Revised")):
        result["periods"] = ";".join(f"{kind} {year}" for kind,year in
                                     zip(("Accounts","BE","RE","BE"),years))
    edges = columns(image)
    if not edges:
        return result
    amounts = sorted((w for w in words if w[0]>=edges[0] and AMOUNT.fullmatch(w[2])),
                     key=lambda w:w[1])
    for x,y,_,height in amounts:
        if x>=edges[1]:
            continue
        pad = max(5,round(height*.62))
        top,bottom = max(0,round(y)-pad), min(image.height,round(y)+pad)
        line = [w for w in words if top<=w[1]<bottom]
        groups = [[w[2] for w in line if left<=w[0]<right]
                  for left,right in zip(edges,edges[1:])]
        if any(len(g)!=1 or not AMOUNT.fullmatch(g[0]) for g in groups):
            continue
        name = " ".join(w[2] for w in sorted(line) if image.width*.17<=w[0]<edges[0]
                        and w[2].isascii() and not AMOUNT.fullmatch(w[2]))
        if not re.search("[a-zA-Z]",name) or re.search(r"\b(total|subtotal|gross|net)\b",name,re.I):
            continue
        result.update(row=name, boundaries=" ".join(map(str,edges)),top=str(top),bottom=str(bottom))
        if assisted:
            result.update({key:g[0] for key,g in zip("abcd",groups)})
        break
    return result


@lru_cache(maxsize=1)
def sources():
    return p.sources()


def suggest(key, image, assisted=False):
    h,n = key.split("-")
    with pymupdf.open(stream=p.source_bytes(h,sources()[h][0]),filetype="pdf") as doc:
        page = doc[int(n)-1]
        pix = page.get_pixmap(dpi=200)
        require(page.rotation==0 and (pix.width,pix.height)==image.size
                and pix.samples==image.convert("RGB").tobytes(), "Unexpected page render")
        sx,sy = image.width/page.rect.width,image.height/page.rect.height
        words = [((x+u)*sx/2,(y+v)*sy/2,s,(v-y)*sy) for x,y,u,v,s,*_ in page.get_text("words")]
        return propose(image,words,page.get_text(),n,assisted)
