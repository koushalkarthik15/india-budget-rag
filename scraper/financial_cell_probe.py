"""Two visually reviewed development cells; never change original OCR evidence."""
import json

from filelock import FileLock
from PIL import Image

from . import document_extraction as p
from .extraction_audit import DEST, require

KEY = "6163c1abb06ea7b2b711ec7dac532ec6f2e955d49929e6ec52e079766d325299-30"
CASES = [
    ("2022-23", (1030, 380, 1175, 435), "7.5%"),
    ("2023-24", (1197, 380, 1320, 435), "10.0%"),
]


def probe():
    import tesserocr as tess

    p.models()
    require(p.digest(p.BASE / "renders.csv") == p.RENDERS_SHA, "Render drift")
    path = p.BASE / (KEY + ".png")
    image_row, = [r for r in p.read(p.BASE / "renders.csv") if r["id"] == KEY]
    require(p.digest(path) == image_row["png_sha"], KEY)
    report, = [r for r in p.read(p.ROOT / "ocr/report.csv") if r["key"] == KEY]
    artifact = p.Path(report["artifact"])
    require(p.digest(artifact) == report["checksum"], "OCR drift")
    words = json.loads(artifact.read_text(encoding="utf8"))["words"]
    rows = []
    with Image.open(path) as image, tess.PyTessBaseAPI(
        path=str(p.MODELS.resolve()), lang="eng", psm=tess.PSM.SINGLE_LINE
    ) as api:
        for fy, box, expected in CASES:
            left, top, right, bottom = box
            original = []
            for w in words:
                x,y,u,v = w["box"]
                if left <= (x+u)/2 <= right and top <= (y+v)/2 <= bottom:
                    original.append(w["text"])
            api.SetImage(image.crop(box))
            prediction = api.GetUTF8Text().strip()
            rows.append(dict(key=KEY, fy=fy, box=box, expected=expected,
                             original=" ".join(original), crop=prediction,
                             confidence=api.MeanTextConf(), exact=prediction == expected))
    DEST.mkdir(exist_ok=True)
    p.save(DEST / "decimal-probe.csv", rows)
    print([(r["original"], r["crop"], r["exact"]) for r in rows])


if __name__ == "__main__":
    with FileLock(str(p.ROOT / "writer.lock"), timeout=0):
        probe()
