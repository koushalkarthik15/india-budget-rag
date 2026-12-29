from unittest.mock import Mock

import pytest

from budget_intelligence import gemini, okrs


@pytest.fixture(autouse=True)
def evidence(monkeypatch):
    rows = {}
    for state in ("AP", "TS"):
        for sector, metric, kind, period, unit, value, direction in [
            ("health", "infant_mortality", "calendar", "2023", "per_1000_live_births", "20", "lower"),
            ("education", "secondary_dropout", "school", "2023-24", "percent", "12.5", "lower"),
            ("agriculture", "rice_yield", "crop", "2023-24", "kg_per_hectare", "3000", "higher"),
        ]:
            rows[state, sector] = dict(state=state, sector=sector, metric=metric, period_type=kind,
                                       period=period, unit=unit, value=value, direction=direction,
                                       citations=["primary", "check"], achievement="unknown")
    rows["AP", "older"] = dict(rows["AP", "health"], period="2021", value="21")
    monkeypatch.setattr(okrs, "indicators", lambda: rows)
    monkeypatch.setattr(gemini, "request_json", Mock(side_effect=AssertionError("Unexpected API call")))
    return rows


def test_default_proposal(evidence):
    proposal = okrs.propose("AP", "health", "2028")
    assert proposal["status"].startswith("PROPOSAL")
    assert proposal["baseline"] == evidence["AP", "health"]
    assert proposal["proposed_target"]["value"] is None
    assert proposal["proposed_owner"] and "below 20" in proposal["key_result"]
    assert proposal["action_method"] == "template"


@pytest.mark.parametrize("sector,period,target", [
    ("education", "2027-28", "11.25"), ("agriculture", "2027-28", "3300.00"),
    ("health", "2028", "18.00"),
])
def test_relative_change(sector, period, target):
    result = okrs.propose("TS", sector, period, improvement="10")
    assert result["proposed_target"]["value"] == target
    assert result["baseline"]["achievement"] == "unknown"
    assert result["proposed_target"]["basis"] == "user scenario"


def test_explicit_baseline():
    result = okrs.propose("AP", "health", "2028", baseline_period="2021", improvement="5")
    assert result["proposed_target"]["value"] == "19.95"


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "101", "0.0001", "10%", "Inf"])
def test_unsafe_scenarios(value):
    with pytest.raises(ValueError):
        okrs.propose("AP", "education", "2027-28", improvement=value, gemini=True)


@pytest.mark.parametrize("sector,period", [
    ("education", "2027"), ("health", "2027-28"), ("health", "2023"),
    ("agriculture", "2027-29"), ("transport", "2028"),
])
def test_invalid_scope(sector, period):
    with pytest.raises(ValueError):
        okrs.propose("TS", sector, period)


def test_no_substitutions():
    with pytest.raises(ValueError):
        okrs.propose("TS", "health", "2027", baseline_period="2021")
    with pytest.raises(ValueError):
        okrs.propose("KA", "health", "2027")


@pytest.mark.parametrize("response", [
    ("ok", {"action": 1, "target": 99}), ("ok", {"action": True}),
    ("ok", {"action": -1}), ("request_failed", None),
])
def test_model_cannot_set_target(monkeypatch, response):
    monkeypatch.setattr(gemini, "request_json", lambda *args: response)
    result = okrs.propose("TS", "health", "2028", gemini=True)
    assert result["action_method"].startswith("template_fallback")
    assert result["proposed_target"]["value"] is None


def test_gemini_limited_to_actions(monkeypatch):
    model = Mock(return_value=("ok", {"action": 2}))
    monkeypatch.setattr(gemini, "request_json", model)
    result = okrs.propose("AP", "education", "2027-28", gemini=True, focus="access")
    assert set(model.call_args.args[2]) == {"objective", "focus", "options"}
    assert result["action_method"] == "gemini_selection"
    assert result["proposed_action"] == okrs.ACTIONS["education"][2]
