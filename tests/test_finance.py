import sqlite3

import pytest

from acquisition import rbi
from scraper import finance as f


@pytest.mark.parametrize("bad", [None, "", "-", "-4", "2,5", "1.234567", "=A1", "NaN"])
def test_invalid_lakhs(bad):
    with pytest.raises(ValueError):
        f.rupees(bad)


def test_indian_grouping():
    assert f.rupees("4,81,119.2") == 48111920000


def test_source_drift(tmp_path, monkeypatch):
    monkeypatch.setattr(rbi, "RAW", tmp_path)
    src = rbi.sources()[0]
    path = rbi.path_for(src)
    path.write_bytes(b"PKaltered")
    with pytest.raises(ValueError):
        rbi.acquire(src)
    assert path.read_bytes() == b"PKaltered"


def test_complete_matrix(tmp_path):
    sources = rbi.sources()
    if not all(rbi.path_for(j).exists() for j in sources):
        pytest.skip("Run acquisition.rbi for offline integration")
    cells = [c for s in sources for c in f.extract(s)]
    refs = rbi.read(rbi.BASE/"cells.csv")
    matrix = rbi.read(rbi.BASE/"comparison.csv")
    facts = f.validate(cells, refs, matrix)
    assert len(facts)==54
    for bad in (cells[:-1], cells[:-1]+cells[:1], [cells[0] | {"inr":0}]+cells[1:]):
        with pytest.raises(ValueError):
            f.validate(bad,refs,matrix)
    for key in ("prs_actual_cr","local_actual_cr","rbi_be_cr"):
        with pytest.raises(ValueError):
            f.validate(cells, refs, [matrix[0] | {key:"0"}]+matrix[1:])
    f.publish(sources,cells,facts,tmp_path)
    db = sqlite3.connect(tmp_path/"finance.sqlite")
    try:
        assert db.execute("SELECT COUNT(*) FROM reconciliation WHERE delta=0").fetchone()==(54,)
        assert db.execute("SELECT COUNT(*) FROM components JOIN sources USING(file_id)").fetchone()==(144,)
        assert db.execute("SELECT inr FROM facts WHERE state='TS' AND fy='2023-24' "
                          "AND sector='health_family' AND stage='actual'").fetchone()==(95336450000,)
    finally:
        db.close()
