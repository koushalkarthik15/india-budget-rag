"""HTTP contract tests with synthetic evidence, no downloads or external calls."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from budget_intelligence import api, okrs


def call(path, body=None):
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app),
                                     base_url="http://test/api/") as client:
            return await client.get(path) if body is None else await client.post(path, json=body)
    return asyncio.run(run())


@pytest.fixture(autouse=True)
def local(monkeypatch):
    monkeypatch.delenv("BUDGET_ALLOW_GEMINI", raising=False)
    facts = {("AP", "2023-24", "health", stage): dict(
        state="AP", fy="2023-24", sector="health_family", stage=stage,
        inr=amount, crore=str(amount // 10_000_000), citations=[dict(cell="A1")])
        for stage, amount in [("BE", 100_000_000), ("actual", 75_000_000)]}
    row = dict(state="AP", sector="health", period_type="calendar", period="2023",
               metric="infant_mortality", unit="per_1000_live_births", value="19",
               direction="lower", source_id="test", page="1", check_id="check",
               check_page="2", check_value="19", target_status="not_verified",
               achievement="unknown", citations=[dict(page="1")])
    monkeypatch.setattr(api.analytics, "financial_facts", lambda: facts)
    monkeypatch.setattr(api.analytics, "indicators", lambda: {"obs": row})
    monkeypatch.setattr(okrs, "indicators", lambda: {"obs": row})
    monkeypatch.setattr(api, "corpus", lambda: SimpleNamespace(keys=["kit"], rows={
        "kit": dict(state="AP", sector="education", document_fy="2023-24",
                    role="programme", listing_only=True)}))
    monkeypatch.setattr(api, "assistant", api.SharedAssistant())


def test_request_id_per_call():
    first = call("query", {"question": "What is missing?"})
    second = call("query", {"question": "test", "gemini": True})
    assert second.status_code == 403
    assert len(first.headers["X-Request-ID"]) == 32
    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]


def test_verification_permission(monkeypatch):
    body = dict(question="test", verify_evidence=True)
    assert call("query", body).status_code == 403
    monkeypatch.setenv("BUDGET_ALLOW_GEMINI", "1")
    assert call("query", dict(body, gemini=True)).status_code == 422
    answer = Mock(return_value=dict(route="abstain", citations=[], answer="No evidence",
                                    verification_status="unsupported"))
    monkeypatch.setattr(api.assistant, "answer", answer)
    assert call("query", body).json()["verification_status"] == "unsupported"
    answer.assert_called_once_with("test", verify_evidence=True)


def test_planner_permission_and_comparison(monkeypatch):
    from budget_intelligence import gemini
    body = dict(question="AP health BE vs actual in 2023-24", gemini_planner=True)
    assert call("query", body).status_code == 403
    monkeypatch.setenv("BUDGET_ALLOW_GEMINI", "1")
    plan = dict(intent="comparison", state="AP", year="2023-24", sector="health",
                stage="BE", compare_stage="actual")
    monkeypatch.setattr(gemini, "request_json", lambda *args: ("ok", plan))
    response = call("query", body).json()
    assert response["route"] == "compare" and "-25.00%" in response["answer"]
    assert response["planning"]["plan"] == plan


def test_coverage_and_incomplete_health():
    assert call("health").status_code == 503
    cells = call("coverage").json()["cells"]
    cell, = [r for r in cells if r["narrative_roles"]]
    assert cell["narrative_roles"] == ["listing"] and not cell["substantive"]


def test_amounts_and_comparison():
    fact, = call("finance?sector=health&stage=actual").json()
    assert fact["inr"] == 75_000_000
    assert fact["citations"][0]["cell"] == "A1"
    path = "comparison?state=AP&sector=health&fy=2023-24&stage=BE"
    assert call(path).status_code == 422
    response = call(path + "&compare_stage=actual").json()
    assert response["change_inr"] == -25_000_000
    assert response["execution_percent"] == "75"


def test_outcomes():
    assert call("outcomes?period=2023").status_code == 422
    assert call("outcomes?period=2023&period_type=school").status_code == 404
    result, = call("outcomes?period=2023&period_type=calendar").json()
    assert result["achievement"] == "unknown"


@pytest.mark.parametrize("path", ["finance?state=KA", "finance?state=AP&state=TS",
                                  "finance?scheme=example", "finance?stage=be",
                                  "coverage?state=AP", "outcomes?period_type=fy"])
def test_invalid_filters(path):
    assert call(path).status_code == 422


@pytest.mark.parametrize("body", [{"question": "   "}, {"question": "a"*1001},
                                  {"question": "test", "gemini": "true"},
                                  {"question": "test", "api_key": "invalid"}])
def test_invalid_query(body):
    assert call("query", body).status_code == 422


def test_abstention():
    result = call("query", {"question": "Did AP achieve its official health target in 2023-24?"})
    assert result.status_code == 200 and result.json()["route"] == "abstain"
    assert not result.json()["citations"]


def test_evidence_failure_does_not_leak(monkeypatch):
    monkeypatch.setattr(api.analytics, "financial_facts", Mock(side_effect=ValueError("private path")))
    for response in [call("finance"), call("query", {"question": "AP health actual in 2023-24"})]:
        assert response.status_code == 503
        assert "private path" not in response.text


def test_gemini_requires_both_switches(monkeypatch):
    answer = Mock(return_value=dict(route="abstain", answer="test", citations=[]))
    monkeypatch.setattr(api.assistant, "answer", answer)
    body = dict(question="test", gemini=True)
    assert call("query", body).status_code == 403
    assert call("okrs", dict(state="AP", sector="health", target_period="2028", gemini=True)).status_code == 403
    answer.assert_not_called()
    monkeypatch.setenv("BUDGET_ALLOW_GEMINI", "1")
    assert call("query", body).status_code == 200
    answer.assert_called_with("test", gemini=True)
    assert call("query", {"question": "test"}).status_code == 200
    answer.assert_called_with("test", gemini=False)


def test_proposal():
    body = dict(state="AP", sector="health", target_period="2028", improvement=10)
    response = call("okrs", body).json()
    assert response["status"].startswith("PROPOSAL")
    assert response["proposed_target"]["value"] == "17.10"
    assert response["baseline"]["achievement"] == "unknown"
    assert call("okrs", dict(body, target_period="2028-29")).status_code == 422
    assert call("okrs", dict(body, improvement=0)).status_code == 422
