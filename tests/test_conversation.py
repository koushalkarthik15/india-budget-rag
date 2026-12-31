"""Stateless turns through the public request and response models."""
import pytest
from pydantic import ValidationError

from budget_intelligence import api, gemini
from budget_intelligence.answers import Assistant
from budget_intelligence.retrieval import Plan


def turn(text, previous=None):
    body = api.Question(question=text, follow_up=(previous or {}).get("follow_up"))
    return api.Answer.model_validate(api.query(body)).model_dump(exclude_none=True)


def test_clarify_then_compare(monkeypatch):
    monkeypatch.setattr(gemini, "request_json", lambda *_: pytest.fail("Unexpected model request"))
    first = turn("How much did Telangana spend on education?")
    assert first["route"] == "clarify" and first["missing_fields"] == ["year"]
    answer = turn("2023-24", first)
    assert answer["route"] == "sql" and answer["citations"]
    assert answer["follow_up"] == dict(state="TS", year="2023-24", sector="education", stage="actual")
    compared = turn("Compare that with Andhra Pradesh.", answer)
    assert compared["route"] == "compare"
    assert "TS FY 2023-24" in compared["answer"] and "AP FY 2023-24" in compared["answer"]
    assert "follow_up" not in compared
    assert turn("2023-24")["route"] == "abstain"


def test_follow_up_replaces_one_dimension():
    first = turn("What was the education budget of AP in 2022-23?")
    assert first["missing_fields"] == ["stage"]
    actual = turn("actual", first)
    assert turn("How about health?", actual)["follow_up"]["sector"] == "health"
    assert turn("What about 2021-22?", actual)["follow_up"]["year"] == "2021-22"
    assert turn("Compare with BE", actual)["answer"].splitlines()[0].count("(BE,") == 1
    assert turn("Compare with 2021-22", actual)["answer"].startswith("AP FY 2021-22")
    assert turn("Compare with RE", actual)["route"] == "abstain"
    assert turn("What about 2025-26?", actual)["route"] == "abstain"
    assert turn("What about Karnataka?", actual)["route"] == "abstain"
    assert turn("What about AP and Karnataka?", actual)["route"] == "abstain"
    fresh = turn("TS agriculture BE in 2023-24", actual)
    assert fresh["follow_up"] == dict(state="TS", sector="agriculture", stage="BE", year="2023-24")


def test_indicator_periods_and_incompatible_turns():
    pending = turn("What was the rice yield in crop year 2022-23?")
    assert pending["missing_fields"] == ["state"]
    answer = turn("Telangana", pending)
    assert answer["route"] == "indicator" and "TS rice yield" in answer["answer"]
    assert turn("FY 2021-22", answer)["route"] == "abstain"
    assert turn("And AP?", answer)["follow_up"]["state"] == "AP"
    assert turn("2022", answer)["route"] == "abstain"
    assert turn("Compare with AP", answer)["route"] == "abstain"


@pytest.mark.parametrize("context", [
    {"state": "KA", "sector": "health"}, {"sector": "health", "year": "2030-31"},
    {"sector": "education", "metric": "rice_yield"}, {"sector": "health", "amount": 1},
    {"metric": "infant_mortality", "year": "2022-23"},
])
def test_bad_client_context(context):
    with pytest.raises(ValidationError):
        api.Question(question="2023-24", follow_up=context)


@pytest.mark.parametrize("question", [
    "Did AP provide school supplies in 2023-24?",
    "Did Telangana provide basic facilities in schools in 2021-22?",
    "Did Telangana introduce English medium in schools in 2022-23?",
])
def test_delivery_claims_stay_blocked(question, monkeypatch):
    monkeypatch.setattr(gemini, "request_json", lambda *_: pytest.fail("Unexpected model request"))
    for verify in (False, True):
        assert Assistant("bm25").answer(question, verify_evidence=verify)["route"] == "abstain"


def test_intent_second_candidate_and_empty_scope():
    assistant = Assistant("bm25")
    q = "Which schools were to receive basic facilities in Telangana in 2021-22?"
    assert assistant.answer(q)["citations"][0]["alias"] == "TS21school"
    listing = Plan("retrieve", "TS", "education", "2021-22", "listing")
    assert assistant.narrative(q, listing, False, True)["verification_status"] == "no_candidates"
    q = "Why did Telangana want farmers to buy machines in 2021-22?"
    assert assistant.answer(q)["citations"][0]["alias"] == "TS21farm"
    q = "Which communities did AP highlight in its 2023-24 health objective?"
    assert assistant.answer(q)["citations"][0]["alias"] == "AP23health"
    assert assistant.answer(q.replace("communities", "communities and employers"))["route"] == "abstain"
