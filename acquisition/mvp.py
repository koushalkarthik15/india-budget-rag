"""Offline MVP v1 freeze, byte verification and benchmark rendering."""
import argparse
import json
from collections import Counter
from itertools import product
from pathlib import Path

import pymupdf
import yaml

from .evidence_queue import AUDIT, OUT, ROOT, digest, read, save, single_writer
from .readiness import load_member, sha

CONFIG = Path("configs/mvp-v1.yaml")
BASE = OUT / "mvp-v1.1"
FILES = ("documents.csv", "requirements.csv", "fixtures.csv")


def one(rows):
    row, = rows
    return row


def select(config):
    states, years, demands = config["states"], config["years"], config["demands"]
    inventory = {r["path"]: r for r in read(AUDIT / "inventory.csv")}
    matrix = read(AUDIT / "sector_matrix.csv")
    components = read(ROOT / "components.csv")
    docs = []

    def add(r, state, start, end, sector, kind, restriction):
        if state not in states or r.get("status") not in (None, "verified", "stored", "review", "screened"):
            raise ValueError(r["path"])
        if not Path(r["path"]).is_file() or not r["url"]:
            raise ValueError(r["path"])
        docs.append(dict(scope=state, start=start, end=end, sector=sector, kind=kind,
                         restriction=restriction, sha256=r["sha256"], url=r["url"],
                         path=r["path"], member=r.get("member",""), parent=r.get("parent",""),
                         root=r.get("root",r["sha256"]), status=r.get("status","inventory")))

    for state, fy in product(states, years):
        for sector, demand in demands.items():
            row = one(r for r in matrix if (r["state"], r["fy"], r["sector"]) == (state, fy, sector))
            add(inventory[row["paths"]], state, fy, fy, sector, "budget", "Demand " + demand)
        for series, vol in [("358","all"), ("359","I"), ("359","II")]:
            slot = f"{state.replace('_','-')}-{series}:{fy}:{vol}"
            add(one(r for r in components if r["slot"] == slot), state, fy, fy,
                "shared", "accounts", slot + "; matched heads only")
        if state == "andhra_pradesh":
            row = one(r for r in inventory.values() if r["folder"] == state
                      and r["fy_start"] == fy[:4] and Path(r["path"]).name.startswith("Volume-VII-1-"))
            add(row, state, fy, fy, "shared", "outcomes", "selected sectors only")
    members = read(OUT / "readiness/full.csv")
    for prefix, (start, end, rule) in config["health_members"].items():
        r = one(r for r in members if r["sha256"].startswith(prefix))
        add(r, r["scope"], start, end, "health", "nhm", rule)
    receipts = read(OUT / "evidence/receipts.csv")
    for token, (sector, rule) in config["tables"].items():
        r = one(r for r in receipts if token in r["url"])
        for state in states:
            add(r, state, years[0], years[-1], sector, "table", rule + "; selected state and periods only")
    reqs = [r for r in read(OUT / "evidence/requirements.csv") if r["scope"] in states
            and r["fy"] in years and r["sector"] in demands]
    expected = {":".join(k) for k in product(states,years,demands,
                ("estimate","spent","target","observed","authority"))}
    if len(reqs) != 90 or {r["id"] for r in reqs} != expected:
        raise ValueError("Incomplete MVP requirements")
    for r in reqs:
        r["priority"] = "MVP"
    return docs, reqs


def fixtures(docs):
    rows = []
    for r in docs:
        state, sector = r["scope"], r["sector"]
        family = state + ":" + sector
        if r["kind"] == "budget":
            split = "test" if family in ("telangana:health","andhra_pradesh:agriculture") else "dev"
            pages = [(1,"bilingual_cover"), (10,"financial_check")]
            if family == "telangana:agriculture" and r["start"] == "2022-23":
                pages[0] = (1, "font_failure")
        elif r["kind"] == "nhm" and r["status"] == "review":
            family = state + ":nhm"
            split = "test" if state == "telangana" else "dev"
            pages = [(p,"scan_check") for p in (1,5,15,30)]
        else:
            continue
        for page, task in pages:
            rows.append(dict(id=f"{r['sha256']}-{page}", sha256=r["sha256"], page=page,
                             scope=state, fy_start=r["start"], sector=sector, family=family,
                             split=split, task=task, label_status="unlabelled"))
    if len(rows) != 48 or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Unexpected benchmark composition")
    return rows


def signature():
    return {p.name: digest(p) for p in [CONFIG, *(BASE / f for f in FILES)]}


def freeze(config):
    if (BASE / "lock.json").exists():
        raise ValueError("Already frozen; verify instead")
    docs, reqs = select(config)
    pages = fixtures(docs)
    for name, rows in zip(FILES, (docs, reqs, pages)):
        save(BASE / name, rows)
    lock = signature()
    with (BASE / "lock.json").open("x") as f:
        json.dump(lock, f, indent=2)
    print(lock, len(docs), len({r["sha256"] for r in docs}), Counter(r["split"] for r in pages))


def process(config, render):
    lock = json.loads((BASE / "lock.json").read_text())
    if lock != signature():
        raise ValueError("Scope or manifest drift")
    docs = read(BASE / "documents.csv")
    pages = read(BASE / "fixtures.csv")
    rendered, checked = [], set()
    for r in docs:
        h, path = r["sha256"], Path(r["path"])
        if h in checked:
            continue
        if digest(path) != r["root"]:
            raise ValueError(path)
        source = path
        if r["member"]:
            source = load_member(path, r["member"], r["parent"], h)
        selected = [p for p in pages if p["sha256"] == h]
        if selected:
            with (pymupdf.open(stream=source, filetype="pdf") if isinstance(source, bytes)
                  else pymupdf.open(source)) as doc:
                for p in selected:
                    page = doc[int(p["page"])-1]
                    if render:
                        data = page.get_pixmap(dpi=config["dpi"]).tobytes("png")
                        dest = BASE / (p["id"] + ".png")
                        if dest.exists() and digest(dest) != sha(data):
                            raise ValueError(f"Render drift: {dest}")
                        if not dest.exists():
                            tmp = dest.with_suffix(".tmp")
                            tmp.write_bytes(data)
                            tmp.replace(dest)
                        rendered.append(dict(id=p["id"], png_sha=sha(data), dpi=config["dpi"],
                                             renderer=pymupdf.VersionBind))
        checked.add(h)
    if render:
        if len(rendered) != len(pages):
            raise ValueError("Incomplete renders")
        save(BASE / "renders.csv", rendered)
    print("Verified", len(checked), "unique sources; rendered", len(rendered))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["freeze","verify","render"])
    action = parser.parse_args().action
    BASE.mkdir(exist_ok=True)
    with single_writer():
        config = yaml.safe_load(CONFIG.read_text())
        if action == "freeze":
            freeze(config)
        else:
            process(config, action == "render")
