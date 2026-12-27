"""Offline archive review inventory. No paths from archives are extracted."""
import argparse
import hashlib
import io
import json
import re
import subprocess
import tempfile
import zipfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path

import olefile
import pymupdf
import rarfile
import xlrd
from defusedxml import ElementTree as ET
from PIL import Image

from .evidence_queue import OUT, digest, read, save, single_writer

DIR = OUT / "readiness"
MIB = 1024**2
POLICY = "screen-1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rar_members(data):
    """bsdtar streams regular files in order. Validate boundaries against RAR metadata."""
    with rarfile.RarFile(io.BytesIO(data), errors="strict") as archive:
        entries = [i for i in archive.infolist() if not i.is_dir()]
        if not entries or archive.needs_password() or any(
            not i.is_file() or i.file_redir or i.CRC is None for i in entries
        ):
            raise ValueError("Unsupported RAR contents")
        total = sum(i.file_size for i in entries)
        if total > 128 * MIB:
            raise ValueError("RAR expansion cap")
        with tempfile.NamedTemporaryFile(dir=DIR, suffix=".rar", delete_on_close=False) as f:
            f.write(data)
            f.close()
            # Windows bsdtar cannot decompress RAR5 directory records in stdout mode.
            names = [i.filename for i in entries]
            result = subprocess.run(["tar", "-xOf", f.name, "--", *names], stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=90, check=True)
        if len(result.stdout) != total:
            raise ValueError("RAR size mismatch")
        pos = 0
        for info in entries:
            block = result.stdout[pos:pos + info.file_size]
            pos += info.file_size
            if zlib.crc32(block) != info.CRC:
                raise ValueError(info.filename)
            yield info.filename, block


def register():
    receipts = read(OUT / "receipts.csv")
    queue = read(OUT / "queue.csv")
    if (len({r["url"] for r in receipts}) != len(queue)
            or Counter(r["url"] for r in receipts) != Counter(r["url"] for r in queue)
            or any(r["status"] != "stored" for r in receipts)):
        raise ValueError("Reconcile queue first")
    rows = []
    members = defaultdict(list)
    for m in read(OUT / "members.csv"):
        if m["flags"]:
            raise ValueError(m["member"])
        members[m["url"]].append(m)
    for r in receipts:
        path = Path(r["path"])
        if digest(path) != r["sha256"]:
            raise ValueError(path)
        base = dict(scope=r["scope"], source=r["source"], url=r["url"],
                    resolved=r["resolved"], root=r["sha256"], path=str(path))
        if path.suffix == ".pdf":
            rows.append(dict(base, member="", parent="", sha256=r["sha256"],
                             ext=".pdf", size=path.stat().st_size, origin="direct"))
            continue
        if not members[r["url"]]:
            raise ValueError("Missing inventory")
        for m in members.pop(r["url"]):
            if m["ext"] == ".zip":
                continue
            if m["ext"] != ".rar":
                rows.append(dict(base, **{k: m[k] for k in
                                      ("member", "parent", "sha256", "ext", "size")}, origin="zip"))
                continue
            data = load_member(path, m["member"], m["parent"], m["sha256"])
            for name, block in rar_members(data):
                h = sha(block)
                dest = DIR / "objects" / h
                if not dest.exists():
                    tmp = dest.with_suffix(".tmp")
                    tmp.write_bytes(block)
                    tmp.replace(dest)
                if digest(dest) != h:
                    raise ValueError(h)
                rows.append(dict(base, member=m["member"] + "!/" + name, parent=m["sha256"],
                                 sha256=h, ext=Path(name).suffix.lower(), size=len(block), origin="rar"))
    if members:
        raise ValueError("Stale archive inventory")
    return rows


def load_member(path, name, parent, expected):
    parts = name.split("!/")
    for n, part in enumerate(parts):
        with zipfile.ZipFile(path) as z:
            if z.getinfo(part).file_size > 512 * MIB:
                raise ValueError("Member expansion cap")
            data = z.read(part)
        if n == len(parts)-2 and sha(data) != parent:
            raise ValueError("Nested parent mismatch")
        path = io.BytesIO(data)
    if sha(data) != expected:
        raise ValueError("Member mismatch")
    return data


def inspect(data, ext):
    stream = io.BytesIO(data)
    flags, sample, details = [], [], {}
    if ext == ".pdf":
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if not doc.is_pdf or doc.needs_pass or not len(doc):
                raise ValueError("Invalid or locked PDF")
            if doc.is_repaired:
                flags.append("repaired")
            details["pages"] = len(doc)
            for i in sorted({0, min(1, len(doc)-1), len(doc)//2, len(doc)-1}):
                sample.append(doc[i].get_text()[:4000])
            if sum(len(t.strip()) for t in sample) < 100:
                flags.append("ocr_review")
    elif ext in {".xlsx", ".xlsm", ".docx", ".pptx"}:
        with zipfile.ZipFile(stream) as z:
            if sum(i.file_size for i in z.infolist()) > 384 * MIB or z.testzip():
                raise ValueError("Office expansion limit or CRC")
            if ext in {".xlsx", ".xlsm"}:
                sheets = ET.fromstring(z.read("xl/workbook.xml")).findall(".//{*}sheet")
                if not sheets:
                    raise ValueError("No worksheets")
                details["sheets"] = [i.get("name") for i in sheets]
                details["hidden"] = sum(i.get("state", "visible") != "visible" for i in sheets)
                sample.extend(details["sheets"])
                formulas = missing = cells = 0
                for name in z.namelist():
                    if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                        with z.open(name) as f:
                            for _, cell in ET.iterparse(f):
                                if cell.tag.endswith("}c"):
                                    cells += 1
                                    if cell.find("{*}f") is not None:
                                        formulas += 1
                                        missing += not bool(cell.findtext("{*}v"))
                                    cell.clear()
                details.update(cells=cells, formulas=formulas, uncached=missing)
                if not cells:
                    flags.append("no_cells")
                if missing:
                    flags.append("uncached")
                if ext == ".xlsm" or any(n.endswith("vbaProject.bin") for n in z.namelist()):
                    flags.append("macro_review")
                if "xl/sharedStrings.xml" in z.namelist():
                    with z.open("xl/sharedStrings.xml") as f:
                        for _, t in ET.iterparse(f):
                            if t.tag.endswith("}t") and t.text:
                                sample.append(t.text)
                            if len(sample) >= 150:
                                break
            else:
                name = "word/document.xml" if ext == ".docx" else "ppt/slides/slide1.xml"
                xml = ET.fromstring(z.read(name))
                sample = [t.text for t in xml.findall(".//{*}t") if t.text][:500]
                if not sample:
                    flags.append("no_text")
    elif ext == ".xls":
        book = xlrd.open_workbook(file_contents=data, on_demand=True)
        try:
            details["sheets"] = book.sheet_names()
            sample.extend(book.sheet_names())
            for i in range(book.nsheets):
                sheet = book.sheet_by_index(i)
                if sheet.nrows:
                    sample.extend(map(str, sheet.row_values(0)[:10]))
                book.unload_sheet(i)
        finally:
            book.release_resources()
        flags.append("legacy_formula_review")
    elif ext == ".doc":
        with olefile.OleFileIO(stream) as doc:
            if not doc.exists("WordDocument"):
                raise ValueError("Not a Word binary")
        flags.append("legacy_text_review")
    elif ext in {".jpeg", ".jpg"}:
        with Image.open(stream) as image:
            image.verify()
        flags.append("image_review")
    else:
        raise ValueError("Unsupported extension")
    return dict(flags=";".join(flags), sample=" ".join(sample)[:12000], **details)


def signals(text):
    terms = {"target": r"targets?|deliverables?|indicators?", "performance": r"achievement|actuals?|progress",
             "finance": r"budget|expenditure|allocation|outlay|financial", "approval": r"approval|corrigendum|\brop\b",
             "proposal": r"\bpip\b|proposal|justification", "health": r"health|nhm|hospital|maternal|immuni"}
    return ";".join(k for k, pattern in terms.items() if re.search(pattern, text.replace("_", " "), re.I))


def lock_file(row):
    return Path(row["member"]).name.startswith("~$") and int(row["size"]) < 512


def report(rows, mode):
    groups = defaultdict(list)
    for r in rows:
        groups[r["url"]].append(r)
    summary = []
    for url, group in groups.items():
        active = [r for r in group if r["status"] != "excluded"]
        counts = Counter(r["status"] for r in group)
        summary.append(dict(scope=group[0]["scope"], url=url, resolved=group[0]["resolved"],
                            occurrences=len(group), unique_candidates=len({r["sha256"] for r in active}),
                            **{k: counts[k] for k in ("screened","review","failed","excluded","pending")},
                            **{k: sum(k in r["text_signals"] for r in active)
                               for k in ("target","performance","finance","approval","proposal","health")}))
    save(DIR / (mode + "-coverage.csv"), summary)


def run(mode):
    DIR.mkdir(exist_ok=True)
    (DIR / "objects").mkdir(exist_ok=True)
    cache = DIR / POLICY
    cache.mkdir(exist_ok=True)
    rows = register()
    counts = Counter(r["sha256"] for r in rows)
    save(DIR / "registry.csv", rows)
    print("Occurrences", len(rows), "unique", len(counts), flush=True)
    for n, row in enumerate(rows):
        h, ext = row["sha256"], row["ext"]
        marker = cache / (h + ext + ".json")
        result = {}
        try:
            if mode == "full" or row["origin"] != "zip":
                if row["origin"] == "zip":
                    data = load_member(row["path"], row["member"], row["parent"], h)
                else:
                    data = (DIR / "objects" / h if row["origin"] == "rar" else Path(row["path"])).read_bytes()
                if sha(data) != h:
                    raise ValueError("Hash mismatch")
                if lock_file(row):
                    result = {"flags": "office_lock"}
                elif marker.exists():
                    result = json.loads(marker.read_text())
                else:
                    result = inspect(data, ext)
                    tmp = marker.with_suffix(".tmp")
                    tmp.write_text(json.dumps(result))
                    tmp.replace(marker)
        except Exception as exc:
            result = {"flags": "failed", "error": str(exc)[:300]}
        sample = result.pop("sample", "")
        row.update(copies=counts[h], status="pending" if not result else
                   "failed" if result["flags"] == "failed" else "review" if result["flags"] else "screened",
                   filename_signals=signals(row["member"].split("!/")[-1].split("/")[-1]),
                   text_signals=signals(sample), details=json.dumps(result))
        if n % 50 == 0:
            print(n, flush=True)
        if lock_file(row) and row["status"] != "failed":
            row.update(status="excluded", details=json.dumps({"flags": "office_lock"}))
    save(DIR / (mode + ".csv"), rows)
    report(rows, mode)
    print(Counter(r["status"] for r in rows))
    return int(any(r["status"] == "failed" for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["pilot", "full"])
    args = parser.parse_args()
    with single_writer():
        raise SystemExit(run(args.mode))
