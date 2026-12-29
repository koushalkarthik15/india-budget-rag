from unittest.mock import Mock

import pytest

from budget_intelligence import gemini, okrs, planning


STEM = okrs.OBJECTIVES["health"]
GOOD = dict(objective=STEM + " in remote communities.",
            action="Pilot follow-up calls with families.",
            second_action="Map referral routes for newborn care.")


@pytest.mark.parametrize("change", [
    {"target": "12"}, {"objective": "Increase crop yield."},
    {"action": "Pilot care at 20 hospitals."}, {"action": "Review official targets."},
    {"action": "Test care because spending increased."}, {"second_action": GOOD["action"]},
    {"action": "Pilot outreach. Dropout fell."}, {"action": None}, {"action": "See https://example.org"},
])
def test_reject_draft(change):
    assert not planning.valid_draft(dict(GOOD, **change), STEM)


def test_trend_directions():
    assert planning.changes([10, 11, 11, 9]) == ["up", "flat", "down"]


@pytest.fixture
def series(monkeypatch):
    facts = {("AP", fy, "health", "actual"): dict(inr=value, citations=["local"])
             for fy, value in zip(planning.YEARS, [100, 110, 125], strict=True)}
    rows = [dict(state="AP", sector="health", period=year, period_type="calendar", value=value,
                 unit="per_1000_live_births", metric="infant_mortality", direction="lower",
                 citations=["primary", "check"]) for year, value in [("2023", "19"), ("2022", "20")]]
    monkeypatch.setattr(planning, "financial_facts", lambda: facts)
    monkeypatch.setattr(okrs, "indicators", lambda: dict(enumerate(rows)))
    return dict(state="AP", sector="health", role="policy", listing_only=False,
                document_fy="2023-24", text="Improve infant mortality monitoring.")


@pytest.mark.parametrize("change", [{"role": "audit"}, {"listing_only": True},
                                    {"state": "TS"}, {"document_fy": "2022-23"},
                                    {"text": "Hospital procurement advice."}])
def test_no_substitution(series, monkeypatch, change):
    search = Mock()
    search.search.return_value = [dict(series, **change)]
    monkeypatch.setattr(planning, "Assistant", lambda: search)
    result = okrs.propose("AP", "health", "2028", contextual=True)
    assert result["planning_evidence"]["policy"] is None
    assert result["action_method"] == "template"


@pytest.mark.parametrize("response,method", [
    (("ok", GOOD), "gemini_contextual_draft"),
    (("ok", dict(GOOD, key_result="fake")), "template_fallback_invalid_draft"),
    (("request_failed", None), "template_fallback_request_failed"),
])
def test_contextual_generation(series, monkeypatch, response, method):
    search = Mock()
    search.search.return_value = [series]
    monkeypatch.setattr(planning, "Assistant", lambda: search)
    model = Mock(return_value=response)
    monkeypatch.setattr(gemini, "request_json", model)
    original = okrs.propose("AP", "health", "2028", improvement="10")
    result = okrs.propose("AP", "health", "2028", improvement="10", contextual=True, gemini=True)
    assert result["action_method"] == method
    for key in ("status", "proposed_target", "baseline", "key_result", "measurement", "proposed_owner"):
        assert original[key] == result[key]
    model.assert_called_once()
    data = model.call_args.args[2]
    assert data == dict(objective_stem=STEM, focus="measurement", metric="infant_mortality",
                        desired_direction="lower", period_type="calendar", indicator_movements=["down"],
                        nominal_fiscal_sector_actual_movements=["up", "up"], policy_background=series["text"])
    if method == "gemini_contextual_draft":
        assert result["objective"] == GOOD["objective"]
        assert result["additional_proposed_action"] == GOOD["second_action"]
    else:
        assert result["objective"] == original["objective"]
        assert "additional_proposed_action" not in result
