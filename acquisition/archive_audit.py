"""Offline coverage audit. Never extract archive paths or execute member content."""
import argparse
import hashlib
import io
import shutil
import stat
import zipfile
from collections import Counter
from pathlib import Path, PureWindowsPath

import pymupdf

from .evidence_queue import OUT, ROOT, TN_LISTED, TN_PLAN, digest, inspect_pdf, read, save, single_writer

AP = "https://nhm.gov.in/New_Update-2021-22/PIP/ROPs-2021-22/Andhra-Pradesh_ROP-2021-22.zip"


def scan(file, url, parent, budget, prefix="", depth=0):
    with zipfile.ZipFile(file) as z:
        seen = set()
        for info in z.infolist():
            if info.is_dir():
                continue
            name = PureWindowsPath(info.filename)
            budget[0] -= info.file_size
            if budget[0] < 0 or info.file_size > 512 * 1024**2:
                raise ValueError("Expansion bound exceeded")
            flags = []
            if name.anchor or ".." in name.parts or ":" in str(name) or name in seen:
                flags.append("path")
            if stat.S_ISLNK(info.external_attr >> 16):
                flags.append("symlink")
            seen.add(name)
            ext = name.suffix.lower()
            nested = ext == ".zip" and depth < 2 and info.file_size <= 64 * 1024**2
            buf = io.BytesIO() if nested else None
            sha = hashlib.sha256()
            with z.open(info) as stream:
                while block := stream.read(1024**2):
                    sha.update(block)
                    if nested:
                        buf.write(block)
            if ext == ".zip" and not nested:
                flags.append("unexpanded")
            key = prefix + info.filename
            yield dict(url=url, parent=parent, member=key, depth=depth, ext=ext,
                       size=info.file_size, sha256=sha.hexdigest(), flags=";".join(flags))
            if nested:
                yield from scan(buf, url, sha.hexdigest(), budget, key + "!/", depth+1)


def register(rows):
    row = next(r for r in rows if r["url"] == AP)
    if row["status"] == "stored":
        return
    src = ROOT / "inbox" / AP.split("/")[-1]
    if src.is_symlink() or src.stat().st_size > 300 * 1024**2:
        raise ValueError("Unexpected manual input")
    sha = digest(src)
    items = list(scan(src, AP, sha, [1024**3]))
    if not any("Record of proceeding Andhra Pradesh" in i["member"] for i in items) or any(
        i["flags"] for i in items
    ):
        raise ValueError("Check AP contents")
    dst = OUT / (sha + ".zip")
    if not dst.exists():
        with src.open("rb") as source, dst.open("xb") as target:
            shutil.copyfileobj(source, target)
    if digest(dst) != sha:
        raise ValueError("Manual copy mismatch")
    backup = OUT / "receipts.before-ap.csv"
    if not backup.exists():
        shutil.copyfile(OUT / "receipts.csv", backup)
    row.update(status="stored", resolved="manual:" + src.name, sha256=sha,
               path=str(dst), error="")
    save(OUT / "receipts.csv", rows)


def register_tn(rows):
    row = next(r for r in rows if r["url"] == TN_LISTED)
    if row["status"] == "stored":
        return
    sha = "28d8769d291427f5c27fcf2e8daec2b03bbadd093484c80d63588a636c1851c5"
    path = OUT / (sha + ".zip")
    if digest(path) != sha:
        raise ValueError("Unexpected TN archive")
    row.update(status="stored", resolved=TN_PLAN, sha256=sha, path=str(path), error="")
    save(OUT / "receipts.csv", rows)


def audit(rows):
    members = []
    for r in rows:
        if r["status"] != "stored":
            print("Missing", r["url"])
            continue
        path = Path(r["path"])
        if digest(path) != r["sha256"]:
            raise ValueError(path)
        if path.suffix == ".zip":
            members.extend(scan(path, r["url"], r["sha256"], [3 * 1024**3]))
        elif inspect_pdf(path) != int(r["pages"]):
            raise ValueError(path)
    counts = Counter(m["sha256"] for m in members)
    for m in members:
        m["copies"] = counts[m["sha256"]]
    save(OUT / "members.csv", members)
    print("stored/unique", sum(r["status"] == "stored" for r in rows),
          len({r["sha256"] for r in rows if r["status"] == "stored"}))
    print("members/unique/repeated groups", len(members), len(counts),
          sum(v > 1 for v in counts.values()), Counter(m["ext"] for m in members),
          Counter(m["flags"] for m in members))
    fixtures = read(OUT / "fixtures.csv")
    for r in fixtures:
        path = Path(r["path"])
        if digest(path) != r["sha256"]:
            raise ValueError(path)
        with pymupdf.open(path) as doc:
            pix = doc[int(r["page"])-1].get_pixmap(dpi=200)
            png = OUT / (r["id"] + ".png")
            r.update(width=pix.width, height=pix.height, png_sha=digest(png),
                     matches=png.read_bytes() == pix.tobytes("png"), renderer=pymupdf.VersionBind)
    save(OUT / "render-audit.csv", fixtures)
    print("render matches", Counter(r["matches"] for r in fixtures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--register-ap", action="store_true")
    parser.add_argument("--register-tn", action="store_true")
    args = parser.parse_args()
    with single_writer():
        rows = read(OUT / "receipts.csv")
        queue = read(OUT / "queue.csv")
        if not len(rows) == len(queue) == len({r["url"] for r in rows}) or sorted(
            r["url"] for r in queue
        ) != sorted(r["url"] for r in rows):
            raise ValueError("Queue mismatch")
        if args.register_ap:
            register(rows)
        if args.register_tn:
            register_tn(rows)
        audit(rows)
