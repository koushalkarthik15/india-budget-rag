"""mvp scope: audit the existing PNGs without repairing or replacing them."""
import json
from pathlib import Path

import pymupdf
import yaml
from PIL import Image

from .mvp import BASE, CONFIG, signature
from .evidence_queue import digest, read, save, single_writer
from .readiness import load_member, sha


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reconcile(fixtures, renders, files):
    ids = {p["id"] for p in fixtures}
    require(len(ids) == len(fixtures) == len(renders) == 48, "Unexpected row count")
    require(ids == {p["id"] for p in renders} == files, "PNG inventory mismatch")
    require(len({p["png_sha"] for p in renders}) == 48, "Duplicate PNG")
    for key in ("sha256", "family"):
        dev = {p[key] for p in fixtures if p["split"] == "dev"}
        test = {p[key] for p in fixtures if p["split"] == "test"}
        require(not dev & test, f"Split overlap: {key}")


def audit():
    require(signature() == json.loads((BASE / "lock.json").read_text()), "Lock drift")
    dpi = yaml.safe_load(CONFIG.read_text())["dpi"]
    fixtures = read(BASE / "fixtures.csv")
    renders = read(BASE / "renders.csv")
    reconcile(fixtures, renders, {p.stem for p in BASE.glob("*.png")})
    records = {p["id"]: p for p in renders}
    docs = {r["sha256"]: r for r in read(BASE / "documents.csv")}
    require(len(docs) == 53, "Source count")
    rows = []
    for h, r in docs.items():
        path = Path(r["path"])
        require(digest(path) == r["root"], str(path))
        data = load_member(path, r["member"], r["parent"], h) if r["member"] else None
        require((sha(data) if data is not None else r["root"]) == h, h)
        pages = [p for p in fixtures if p["sha256"] == h]
        if not pages:
            continue
        with (pymupdf.open(stream=data, filetype="pdf") if data is not None
              else pymupdf.open(path)) as doc:
            for p in pages:
                key = p["id"]
                record = records[key]
                number = int(p["page"])
                require(key == f"{h}-{number}" and 1 <= number <= len(doc), key)
                require(int(record["dpi"]) == dpi and record["renderer"] == pymupdf.VersionBind, key)
                png = BASE / (key + ".png")
                page = doc[number-1]
                pix = page.get_pixmap(dpi=dpi)
                require(digest(png) == record["png_sha"] == sha(pix.tobytes("png")), key)
                with Image.open(png) as im:
                    require(im.format == "PNG" and im.size == (pix.width, pix.height), key)
                    im.load()
                    hist = im.convert("L").histogram()
                    ink = round(100 * sum(hist[:200]) / sum(hist), 3)
                    rows.append(dict(p, width=im.width, height=im.height, dark_pct=ink,
                                     rotation=page.rotation, native_chars=len(page.get_text().strip()),
                                     png_sha=record["png_sha"]))
    require(len(rows) == 48, "Missing source")
    save(BASE / "render-audit.csv", rows)
    print("Verified 53 sources and 48 PNGs:", pymupdf.VersionBind, dpi, "dpi")


if __name__ == "__main__":
    with single_writer():
        audit()
