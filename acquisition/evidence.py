"""evidence matrix. Evidence obligations are independent of candidate downloads."""
import argparse
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .evidence_queue import AUDIT, OUT, ROOT, STATES, acquire, digest, index_page, inspect_pdf
from .evidence_queue import legacy, read, redact, retry, save, single_writer

DEST = OUT / "evidence"
SECTORS = ("education", "agriculture", "health")
PARLIAMENT = "https://sansad.in/getFile/"
KERALA = "https://budget.kerala.gov.in/"
INDIA = "https://www.indiabudget.gov.in/"
QUESTIONS = [
    ("B", "185/AU192_Isy66A", "School dropout data"),
    ("C", "186/AU1504_vBG4UL", "Millet production incentives"),
    ("D", "183/AU910_IsiqoO", "PMSMA services"),
    ("D", "182/AU1925_nx2K3Y", "Antenatal care"),
    ("C", "184/AU4894_tIMEab", "Agricultural productivity"),
    ("C", "184/AU375_vEDg84", "Kerala food production assistance"),
    ("B", "184/AU969_BxOT3C", "Dropouts by social group"),
]


def matrix(sectors, components):
    baseline = {(r["state"], r["fy"], r["sector"]): r for r in sectors}
    from .benchmark import accounts
    slots = {r["slot"] for r in components if r["status"] == "verified"}
    for state in [*STATES, "union"]:
        for year in range(2021, 2027):
            fy = f"{year}-{year-1999}"
            recorded = state != "union" and year <= 2024 and not accounts(state, fy, slots)
            for sector, outcome in zip(SECTORS, "BCD"):
                existing = baseline[state, fy, sector]
                for role, stream, layer, need in [
                    ("estimate", "A", "finance", "final demand; grant; original BE; currency scale"),
                    ("spent", "A", "finance", "closed accounts; matching head; audited actual"),
                    ("target", outcome, "performance", "indicator; definition; baseline; approved target"),
                    ("observed", outcome, "performance", "measured result; reference period; denominator; source"),
                    ("authority", outcome, "support", "policy or approval; date; amendments; applicable scope"),
                ]:
                    hint = ""
                    if role == "estimate" and existing["paths"]:
                        hint = existing["basis"]
                    if role == "spent" and recorded:
                        hint = "account volumes recorded; head not matched"
                    if role == "target" and state == "union":
                        hint = "outcome book recorded; indicator not matched"
                    yield dict(id=f"{state}:{fy}:{sector}:{role}", scope=state, fy=fy,
                               sector=sector, role=role, stream=stream, layer=layer,
                               requirement=need, baseline=hint, status="unadjudicated",
                               priority="P1" if role == "estimate" and state in
                               {"karnataka","kerala","tamil_nadu","union"} else "P2")


def candidate(stream, title, source, url, scope="multi_state", edition="inspect", sector=""):
    return dict(stream=stream, scope=scope, edition=edition,
                sector=sector or dict(zip("BCD", SECTORS)).get(stream, "cross_sector"),
                title=title, source=source, url=url)


def seeds():
    for stream, slug, title in QUESTIONS:
        root = "loksabhaquestions/annex/"
        if slug.endswith(("tIMEab", "vEDg84")):
            url = PARLIAMENT + root + slug + ".pdf?source=pqals"
        else:
            url = PARLIAMENT + "lsapps/" + root + slug + ".pdf?source=lsapps"
        yield candidate(stream, title, url, url, "kerala" if "Kerala" in title else "multi_state")
    for name in ("RevisedDemandsforGrantseng", "RevisedAFSeng", "MemorandumofAlterationstotheOriginalBEeng"):
        yield candidate("A", name, KERALA + "portal/home",
                        KERALA + "keralabudgetdoc/2026_27_REV/" + name + ".pdf",
                        "kerala", "2026-27 revised")
    for number, stream, label in [
        ("8.3","B","Gross enrolment ratio"), ("8.4","B","Recognised institutions"),
        ("1.15","C","Crop production"), ("1.16","C","Crop area"), ("1.17","C","Crop yield"),
        ("1.18","C","Largest producing states only"), ("8.2","D","Birth death and infant mortality"),
        ("8.13","D","Infant mortality"), ("8.14","D","Under five mortality"),
    ]:
        source = INDIA + "budget2025-26/economicsurvey/"
        yield candidate(stream, label, source, source + f"doc/stat/tab{number}.pdf",
                        "national_context" if number in {"8.3","8.4","1.15","1.16","1.17"}
                        else "multi_state", "survey archive 2025-26")


def departments(source, html, fy):
    for a in BeautifulSoup(html, "html.parser").select("a[href]"):
        title = " ".join(a.get_text().split())
        if not re.fullmatch(r"(?:\./)?doc/eb/sbe\d+\.pdf", a["href"], re.I):
            continue
        for sector, pattern in zip(SECTORS, ("school education", "agriculture.*farmers", "health and family")):
            if re.search(pattern, title, re.I):
                yield candidate("A", title, source, urljoin(source, a["href"]), "union", fy, sector)


def plan():
    rows = list(matrix(read(AUDIT / "sector_matrix.csv"), read(ROOT / "components.csv")))
    save(DEST / "requirements.csv", rows)
    queue = list(seeds())
    issues = []
    for year in range(2026, 2020, -1):
        fy = f"{year}-{year-1999}"
        source = INDIA if year == 2026 else INDIA + f"budget{fy}/"
        try:
            html = retry(lambda: index_page(source))
            if year == 2026 and b"2026-27" not in html:
                raise ValueError("Check current edition")
            found = list(departments(source, html, fy))
            for sector in SECTORS:
                if not any(r["sector"] == sector for r in found):
                    issues.append((fy, sector))
            queue.extend(found)
        except Exception as exc:
            issues.append((fy, redact(exc)))
    # Keep the archived pilot stable even when the current edition changes.
    queue = list({r["url"]: r for r in queue}.values())
    first = [next(r for r in queue if r["stream"] == s) for s in "ABCD"]
    first[0] = next((r for r in queue if r["edition"] == "2025-26"), first[0])
    save(DEST / "queue.csv", first + [r for r in queue if r not in first])
    print(len(rows), "requirements;", len(queue), "URLs; missing Union links:", issues)
    return int(bool(issues))


def pilot_links(records):
    """Manually checked table scopes. Do not infer coverage from state-name hits."""
    reviewed = {
        "69c107d9d0462f4d4e26bce1f9e9281510f3f513d3bba7945e71a4b8ed7f6fb9",
        "4c64fbfe43a369f073287c902132f4566a6f5da361a214cb72ff7ea503f28ea7",
        "1af55a7ee6188d9f3b910d24c1e3428d4bcf3e4f7bc86d7ae75fc8486565fad6",
        "c497ab3a9452af0178db7f76472b9740532f8c56de392a94766e536f09bfa5bd",
    }
    for r in records:
        if r["status"] != "stored" or r["sha256"] not in reviewed:
            continue
        def link(state, year, role, pages, metric, period):
            fy = f"{year}-{year-1999}"
            return dict(id=f"{state}:{fy}:{r['sector']}:{role}", sha256=r["sha256"],
                        url=r["url"], pages=pages, metric=metric, period=period,
                        status="candidate_only")
        if r["url"] == INDIA + "budget2025-26/doc/eb/sbe1.pdf":
            yield link("union", 2025, "estimate", "1", "Agriculture BE crore", "fiscal")
        for state in STATES:
            if "AU192_Isy66A" in r["url"]:
                for year in range(2021, 2024):
                    yield link(state, year, "observed", "2", "Dropout by school stage", "academic")
            if "AU1504_vBG4UL" in r["url"] and state != "kerala":
                yield link(state, 2024, "observed", "3", "Total millet area production yield", "crop")
            if "AU910_IsiqoO" in r["url"]:
                for year in range(2021, 2024):
                    yield link(state, year, "observed", "9-10", "PMSMA antenatal service count", "programme FY")
                    yield link(state, year, "spent", "7-8", "Provisional PMSMA expenditure lakh; reconcile accounts", "fiscal")


def batch(verify, limit):
    path = DEST / "receipts.csv"
    ledger = {r["url"]: r for r in read(path)} if path.exists() else {}
    known = legacy()
    old = set(known[1])
    for p in (ROOT / "components.csv", OUT / "receipts.csv", OUT / "readiness/registry.csv"):
        old.update(r["sha256"] for r in read(p))
    checked = failures = 0
    queue = read(DEST / "queue.csv")
    for item in queue:
        url = item["url"]
        row = ledger.get(url, dict(item, resolved="", sha256="", path="", pages="",
                                   status="pending", error="", checked="", overlap=""))
        if not verify and row["status"] == "stored":
            continue
        if limit and checked >= limit:
            break
        checked += 1
        try:
            if verify:
                if not row["sha256"]:
                    raise ValueError(row["error"] or "Not acquired")
                p = Path(row["path"])
                if digest(p) != row["sha256"] or inspect_pdf(p) != int(row["pages"]):
                    raise ValueError("Stored content changed")
            else:
                resolved, h, p, pages = acquire("phase22", url, known)
                row.update(resolved=resolved, sha256=h, path=p, pages=pages)
            row.update(status="stored", error="", overlap=row["sha256"] in old)
        except Exception as exc:
            failures += 1
            row.update(status="failed", error=redact(exc))
        row["checked"] = datetime.now(timezone.utc).isoformat()
        ledger[url] = row
        save(path, list(ledger.values()))
        print(item["stream"], item["title"], row["status"], row["error"], flush=True)
    links = list(pilot_links(ledger[r["url"]] for r in queue if r["url"] in ledger))
    if links:
        save(DEST / "pilot-links.csv", links)
    print("queue", len(queue), "checked", checked, "failed", failures)
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["plan","run","verify"])
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    DEST.mkdir(exist_ok=True)
    with single_writer():
        raise SystemExit(plan() if args.action == "plan" else batch(args.action == "verify", args.limit))
