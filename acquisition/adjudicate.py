"""metadata metadata decisions for the pinned v1 manifest, not fact approvals."""
import json
import tempfile
from collections import Counter
from pathlib import Path

from .catalog import BASE, OUT, VERSION, build, digest, normalize, read, save, single_writer, write_catalog

RELEASE = "catalog-v2"
GRANTS = {
    # Physical contents pages, then printed XII, XVI and XXVII starts.
    "95ffe6d5": ("4-5", "118/153/236"),
    "6126f180": ("5-6", "111/149/219"),
    "dd26961b": ("5-6", "121/162/242"),
    "8c1c14b5": ("4-5", "118/145/243"),
    "ad7b7cc0": ("4-5", "115/148/234"),
    "7625880f": ("5-6", "125/152/254"),
}
HEADS = {
    "ce40160e": "55/60/79", "92cfa127": "52/57/77", "5dea5ce1": "52/59/82",
    "d318efb6": "50/54/70", "e3d92000": "49/54/70", "629d439a": "53/57/73",
}
NHM = {
    "43819498": ("2024-26", "revised", "Sheet1 (2) rows 1-6",
                 "Keep B:J and M within frozen range; progress and likely achievement are not actuals"),
    "1db0e763": ("2022-24", None, "pp1-2", "Separate 2021-22 progress and forecast from later targets"),
    "9d5c1b2e": ("2021-22", None, "All three sheets rows 1-2",
                 "Select 2021-22 target column F; exclude 2020-21 comparators"),
    "6c630903": ("2022-24", "revised", "DOCX Annexure 2 opening table",
                 "Reconstruct split runs and distinguish progress from forecasts"),
    "6163c1ab": ("2022-24", None, "pp1,5,15,30", "OCR approved vs proposed and annual target columns"),
    "bc25ae24": ("2022-24", None, "pp1,5,15,30", "OCR annual targets; do not copy AP values"),
    "80a59e88": ("2021-22", None, "p1", "Separate sanctioned amounts from spending"),
    "bf822477": ("2021-22", None, "pp1,57", "Check continuation with framework; no assumed part number"),
    "afd3f4ab": ("2021-22", None, "p1 framework and p5 table",
                 "Part 2 from archive name only; rotate p5 clockwise 90 degrees for review"),
    "4bfcd8d2": ("2023-24", "supplement", "pp1-2",
                 "Letter uses crore and annexure uses lakh; reconcile amendments"),
    "a561b4be": ("2023-24", "supplement", "pp1-2",
                 "Additional approvals only; check base overlap and amount units"),
}


def decision(row):
    h, family = row["sha256"][:8], row["family"]
    if family == "appropriation_accounts":
        toc, starts = GRANTS[h]
        return (f"contents pp{toc}", "XII/XVI/XXVII printed starts " + starts,
                "Match printed labels to physical pages; reconcile voted/charged and recoveries")
    if family == "finance_accounts":
        if row["volume"] == "I":
            return ("p1 and finance accounts guide p13", "Volume I summary context",
                    "No automatic department allocation; cross-check against detailed volume")
        return ("physical page leads " + HEADS[h], "2202/2210/2401 candidate heads only",
                "Inspect row alignment and subheads; major heads are not whole grants")
    if family == "outcome_budget":
        return ("contents pp3-4", "School Education, Agriculture Department, Health and Family Welfare",
                "Match schemes and periods by name; contents numerals are not demand IDs")
    if family == "parliamentary_reply":
        ap = row["state"] == "andhra_pradesh"
        return {
            "education": ("p2", "UDISE+ dropout by stage; academic 2021-22 through 2023-24",
                          "Keep stages distinct and verify zero conventions"),
            "agriculture": ("p5", "Maize productivity kg/ha; crop 2021-22 through 2023-24",
                            "Select final three columns; not a programme achievement"),
            "health": ("pp7,9; note p8" if ap else "pp8,10; header pp7,9",
                       "PMSMA provisional expenditure lakh and antenatal service counts",
                       "Keep AP dashes null, not zero; not ANC coverage" if ap else
                       "Exclude earlier years; not audited spending or ANC coverage"),
        }[row["sector"]]
    period, _, locator, action = NHM[h]
    return locator, "NHM " + period + " " + family, action


def review(rows):
    decisions = []
    for row in rows:
        row["version"] = RELEASE
        if not row["review"]:
            continue
        locator, scope, action = decision(row)
        previous = row["review"]
        h = row["sha256"][:8]
        def record(field, value, status="checked"):
            row[field] = value
            row["provenance"][field] = dict(value=value, evidence=locator, status=status,
                                             confidence="high" if status == "checked" else "medium")
        record("locator", locator)
        record("scope_note", scope, "candidate" if h in HEADS else "checked")
        if h in NHM:
            period, edition, _, _ = NHM[h]
            record("programme_cycle", period)
            record("family", row["family"])
            if edition:
                record("edition", edition)
            if period in ("2021-22","2023-24"):
                record("document_fy", period)
            if h == "4bfcd8d2":
                record("letter_date", "2023-05-19")
        record("next_check", action, "recorded")
        row["review"] = "extraction_check" + (";prior_review" if "prior_review" in previous else "")
        decisions.append(dict(link_id=row["link_id"], sha256=row["sha256"], state=row["state"],
                              family=row["family"], previous=previous, locator=locator,
                              finding=scope, disposition="metadata_reviewed", remaining=action))
    return decisions


def publish():
    build()
    parent, dest = OUT / VERSION, OUT / RELEASE
    raw = read(BASE / "documents.csv")
    rows = list(normalize(raw))
    original = [json.loads(line) for line in (parent / "catalog.jsonl").read_text(encoding="utf8").splitlines()]
    if rows != original:
        raise ValueError("Parent catalog mismatch")
    decisions = review(rows)
    if len(decisions) != 38 or len({d["link_id"] for d in decisions}) != 38:
        raise ValueError("Incomplete review")
    inputs = {"parent":digest(parent / "lock.json"), "policy":digest(Path(__file__))}
    if dest.exists():
        lock = json.loads((dest / "lock.json").read_text())
        if lock["inputs"] != inputs or any(digest(dest / k) != v for k,v in lock["outputs"].items()):
            raise ValueError("Release drift")
        print("Verified existing", RELEASE)
        return
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        stage = Path(tmp) / RELEASE
        stage.mkdir()
        write_catalog(stage, rows, read(BASE / "requirements.csv"))
        save(stage / "decisions.csv", decisions)
        lock = dict(inputs=inputs, outputs={p.name:digest(p) for p in stage.iterdir()})
        (stage / "lock.json").write_text(json.dumps(lock, indent=2))
        stage.rename(dest)
    print(RELEASE, Counter(d["family"] for d in decisions))


if __name__ == "__main__":
    with single_writer():
        publish()
