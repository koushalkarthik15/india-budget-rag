"""Check the analysis-to-proposal handoff against the validated local evidence."""
import asyncio

import httpx
import pytest

from budget_intelligence import api, gemini
from budget_intelligence.answers import Assistant


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(api, "assistant", Assistant("bm25"))
    monkeypatch.setattr(gemini, "request_json", lambda *_: pytest.fail("Unexpected provider call"))


def test_indicator_to_reviewable_proposal():
    async def journey():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app),
                                     base_url="http://test/api/") as client:
            answer = await client.post("query", json={
                "question": "What was Telangana rice yield in crop year 2022-23?"})
            choice, = answer.json()["planning_scopes"]
            assert choice.pop("baseline_period") == "2022-23"
            assert choice == {"state": "TS", "sector": "agriculture"}
            preview = (await client.get("planning-evidence", params=choice)).json()
            assert preview["policy"] is None
            assert len(preview["actuals"]) == len(preview["observations"]) == 3
            proposal = (await client.post("okrs", json=dict(
                **choice, baseline_period="2022-23", target_period="2027-28",
                contextual=True, focus="access"))).json()
            assert proposal["planning_evidence"] == preview
            assert proposal["baseline"]["citations"] == answer.json()["citations"]
            assert proposal["status"] == "PROPOSAL - human review required"
            assert proposal["proposed_target"]["value"] is None
            for params in ({"state": "AP"}, dict(choice, state="KA"), dict(choice, gemini=True)):
                assert (await client.get("planning-evidence", params=params)).status_code == 422
    asyncio.run(journey())


def test_scope_comes_from_evidence():
    for question in ("AP education actual in 2021-22", "What school supplies did AP describe in 2023-24?"):
        result = api.query(api.Question(question=question))
        assert result["planning_scopes"] == [dict(state="AP", sector="education")]
    assert "planning_scopes" not in api.query(api.Question(question="Karnataka transport actual in 2024-25"))


def test_comparison_requires_state_choice():
    result = api.query(api.Question(question="Compare with AP", follow_up=dict(
        state="TS", sector="health", year="2023-24", stage="actual")))
    assert result["planning_scopes"] == [dict(state=s, sector="health") for s in ("TS", "AP")]
