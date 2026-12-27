import json
import sqlite3

import pytest

from acquisition.catalog import classify, jurisdiction, normalize, write_catalog, year


def source(**changes):
    row = dict(scope="AP", start="2021-22", end="2023-24", kind="table",
               sector="education", restriction="p2; AP only", status="stored",
               path="reply.pdf", member="", sha256="a"*64, root="a"*64,
               url="https://sansad.in/AU192_Isy66A.pdf")
    return dict(row, **changes)


def test_period_and_scope():
    assert jurisdiction("Andhra-Pradesh") == "andhra_pradesh"
    assert jurisdiction("TG") == "telangana"
    with pytest.raises(ValueError):
        jurisdiction("union")
    for label in ("2021-23", "2024-25", "2020-21"):
        with pytest.raises(ValueError):
            year(label)
    fields = classify(source())
    assert fields["period_type"]["value"] == "academic"
    assert fields["window_end_inclusive"]["value"] == 2024
    assert fields["reply_date"]["value"] == "2025-07-21"
    for field in ("publication_date", "estimate_basis", "table_year", "document_fy"):
        assert fields[field]["value"] is None


def test_budget_scope():
    row = source(kind="budget", end="2021-22", restriction="Demand XII")
    assert classify(row)["department"]["value"] == "School Education"
    with pytest.raises(ValueError):
        classify(dict(row, sector="health"))


def test_links_round_trip(tmp_path):
    rows = [source(), source(scope="TS", restriction="p2; TS only")]
    records = list(normalize(rows))
    write_catalog(tmp_path, records, [])
    db = sqlite3.connect(tmp_path / "catalog.sqlite")
    try:
        assert db.execute("SELECT count(*) FROM documents").fetchone() == (1,)
        assert db.execute("SELECT count(*),sum(approved) FROM links").fetchone() == (2,0)
        assert [json.loads(r[0]) for r in db.execute("SELECT raw FROM links ORDER BY rowid")] == rows
    finally:
        db.close()


def test_url_versions_not_archive_siblings():
    r = source(kind="nhm", member="a.xlsx", sector="health", restriction="key deliverables",
               status="review")
    sibling = dict(r, member="b.xlsx", sha256="b"*64)
    assert all("source_versions" not in x["review"] for x in normalize([r,sibling]))
    changed = dict(sibling, root="c"*64)
    assert all("source_versions" in x["review"] and "prior_review" in x["review"]
               for x in normalize([r,changed]))
