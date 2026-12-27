import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest

from budget_intelligence import analytics as app


def test_read_fact_and_reject_drift():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript(Path("scraper/finance.sql").read_text())
        key = ("TS", "2023-24", "health_family", "actual")
        db.execute("INSERT INTO facts VALUES (?,?,?,?,30000000,'3','validated','1:A1;1:A2')", key)
        source = dict(file_id="1", issued="example", state="TS", appendix="II",
                      sheet="sheet", sha256="digest", url="https://example.org")
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)", tuple(source.values()))
        refs = []
        for n in (1, 2):
            cell = f"A{n}"
            amount = n * app.CRORE
            db.execute("INSERT INTO components VALUES ('1',?,?,?,?,?,?,'II','0','n',?)",
                       (cell, *key, cell, amount))
            refs.append(dict(source, cell=cell, item=cell, inr=amount))
        fact = app.read_fact(db, key, refs)
        assert fact["inr"] == 30_000_000 and len(fact["citations"]) == 2
        db.execute("UPDATE sources SET url='changed'")
        with pytest.raises(ValueError, match="mismatch"):
            app.read_fact(db, key, refs)
        db.execute("UPDATE facts SET status='pending'")
        with pytest.raises(ValueError, match="Missing"):
            app.read_fact(db, key, refs)


BASE = dict(state="AP", sector="education_group", fy="2021-22", stage="BE", inr=200)


def test_comparisons():
    result = app.compare(BASE, dict(BASE, stage="actual", inr=175))
    assert result["change_inr"] == -25
    assert result["change_percent"] == Decimal("-12.5")
    assert result["execution_percent"] == Decimal("87.5")
    assert app.compare(BASE, dict(BASE, state="TS", inr=250))["change_percent"] == 25
    assert app.compare(BASE, dict(BASE, fy="2022-23", inr=300))["change_inr"] == 100
    assert app.compare(BASE, dict(BASE, stage="RE", inr=150))["change_percent"] == -25
    zero = app.compare(dict(BASE, inr=0), dict(BASE, stage="actual"))
    assert zero["execution_percent"] is zero["change_percent"] is None


@pytest.mark.parametrize("change", [{}, {"sector": "health_family"},
                                    {"state": "TS", "stage": "actual"}, {"fy": "2020-21"}])
def test_incomparable(change):
    with pytest.raises(ValueError):
        app.compare(BASE, dict(BASE, **change))


@pytest.mark.parametrize("question", [
    "What was Telangana health in 2023-24?",
    "What was Telangana rice yield in school year 2022-23?",
    "What was AP secondary dropout in FY 2023-24?",
    "What was AP Scheduled Tribe IMR in calendar year 2022?",
    "How much did Telangana spend on Rythu Bhima in 2021-22?",
    "What was AP health actual in 2025-26?",
    "What was AP education actual in 2021-22 or 2022-23?",
    "Did AP health expenditure cause lower IMR in 2021-22?",
])
def test_no_fallback(question):
    with pytest.raises(ValueError):
        app.answer(question)


def test_explicit_scopes(monkeypatch):
    monkeypatch.setattr(app, "financial_facts", lambda: {
        ("TS", "2023-24", "health", "actual"): "spent",
        ("AP", "2021-22", "education", "RE"): "revised",
    })
    monkeypatch.setattr(app, "indicators", lambda: {
        ("AP", "infant_mortality", "calendar", "2022"): "observed",
    })
    assert app.answer("How much did TS spend on health in FY 2023-24?") == "spent"
    assert app.answer("AP education re in 2021-22") == "revised"
    assert app.answer("What was AP IMR in calendar year 2022?") == "observed"

