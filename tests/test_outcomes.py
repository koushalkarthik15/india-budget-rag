import sqlite3

import pytest

from scraper import outcomes as o
from scraper.financial_signoff import verify_store


def test_rounding_and_mismatches():
    o.compare("dropout","16.29","16.3")
    for values in [("dropout","16.29","16.2"),("imr","19","20"),("rice","..","0"),
                   ("dropout","101","101")]:
        with pytest.raises(ValueError):
            o.compare(*values)


def test_year_guard():
    with pytest.raises(ValueError, match="Year mismatch"):
        o.extract(o.HEADERS["rice"]+" 2019-20 Andhra Pradesh 1 2 3", "rice","AP")


def test_outcome_archive():
    if not all((o.ROOT/(j["sha256"]+".pdf")).exists() for j in o.read(o.BASE/"sources.csv")):
        pytest.skip("Acquire outcome PDFs for offline verification")
    rows = list(o.panel())
    assert len({(j["state"],j["metric"],j["period"]) for j in rows})==18
    assert all(j["achievement"]=="unknown" and j["target_status"]=="not_verified" for j in rows)
    assert {j["period_type"] for j in rows}=={"calendar","school","crop"}
    assert [j["value"] for j in rows if j["state"]=="TS" and j["metric"]=="infant_mortality"]==["20","18","18"]


def test_store_drift():
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("CREATE TABLE facts(inr INTEGER); INSERT INTO facts VALUES(123);")
        with pytest.raises(ValueError,match="facts drift"):
            verify_store(db,{"facts":[{"inr":124}]})
    finally:
        db.close()


def test_changed_pdf(tmp_path,monkeypatch):
    import acquisition.outcomes as acquisition
    monkeypatch.setattr(acquisition,"ROOT",tmp_path)
    (tmp_path/("a"*64+".pdf")).write_bytes(b"%PDFchanged")
    with pytest.raises(ValueError,match="changed"):
        acquisition.source({"sha256":"a"*64,"id":"changed"})
