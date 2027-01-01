"""Follow-up meaning, safety boundaries and partial record recovery."""
from unittest.mock import Mock

import pytest

from budget_intelligence import api, editions, gemini
from budget_intelligence.answers import Assistant
from budget_intelligence.evidence_verification import permitted
from budget_intelligence.retrieval import discovery_allowed


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(api, "assistant", Assistant("bm25"))
    monkeypatch.setattr(gemini, "request_json", Mock(side_effect=AssertionError("Unexpected provider call")))


def turn(question, previous=None, **options):
    raw = api.query(api.Question(question=question, follow_up=(previous or {}).get("follow_up"), **options))
    return api.Answer.model_validate(raw).model_dump(exclude_none=True)


@pytest.mark.parametrize("edit", [
    "Keep that state and year but switch to revised estimates.",
    "Revised estimate, please!", "Could you show me the RE instead?", "Use revised estimates now.",
])
def test_change_stage(edit):
    first = turn("How much did Andhra Pradesh spend on education in 2022-23?")
    second = turn("And Telangana?", first)
    last = turn(edit, second)
    assert last["route"] == "sql" and last["citations"]
    assert last["follow_up"] == dict(state="TS", sector="education", year="2022-23", stage="RE")


def test_clarify_and_change_sector():
    pending = turn("How much did AP spend on agriculture?")
    year = turn("FY 2021-22 please.", pending)
    result = turn("Now show health instead for that same year.", year)
    assert result["follow_up"] == dict(state="AP", sector="health", stage="actual", year="2021-22")
    assert turn("previous year", result)["route"] == "abstain"
    assert turn("and next financial year?", result)["follow_up"]["year"] == "2022-23"


@pytest.mark.parametrize("question,missing,reply", [
    ("What was the revised estimate for health and family welfare in Telangana?", "year", "2022-23"),
    ("I need the actual education expenditure for FY 2021-22. Which figure should I use?", "state", "AP"),
    ("For AP education in FY 2023-24 what budget figure should I use?", "stage", "Budget estimates"),
])
def test_only_missing_dimension(question, missing, reply):
    pending = turn(question)
    assert pending["missing_fields"] == [missing] and not pending["citations"]
    assert turn(reply, pending)["route"] == "sql"


def test_indicator_to_initiative(monkeypatch):
    if not editions.snapshot_path(editions.SNAPSHOT).exists():
        pytest.skip("Requires the reviewed local snapshot")
    monkeypatch.setattr(api, "assistant", Assistant("bm25", expanded=True))
    first = turn("What was Telangana IMR in calendar year 2022?")
    later = turn("And the following calendar year?", first)
    assert later["follow_up"]["year"] == "2023"
    assert turn("next year", later)["route"] == "abstain"
    assert turn("next fiscal year", first)["route"] == "abstain"
    policy = turn("Which state initiative aims to lower that rate by encouraging institutional births?", later)
    assert policy["citations"][0]["alias"] == "ts-outlook-2023-p167"
    assert policy["citations"][0]["claim_period"] is None
    assert turn("Which initiative lowered that rate in Hyderabad?", later)["route"] == "abstain"


@pytest.mark.parametrize("question", [
    "Keep the same year and use Karnataka", "AP and TS", "actual and BE", "not health",
    "next calendar year", "FY 2022-23 or 2023-24", "2023-24 please for Guntur district",
    "change the stage to actual for scholarships", "what about next year for just the scheme?",
])
def test_no_silent_scope_expansion(question):
    previous = turn("TS education RE in 2021-22")
    assert turn(question, previous)["route"] == "abstain"


@pytest.mark.parametrize("question,action,key,value", [
    ("Move the reporting window forward by one.", "advance", "year", "2023-24"),
    ("Can we roll that back a period?", "rewind", "year", "2021-22"),
    ("What would that look like in the other state?", "other_state", "state", "AP"),
    ("I'd prefer what was really spent instead.", "actual_spending", "stage", "actual"),
])
def test_semantic_edit_without_history(monkeypatch, question, action, key, value):
    previous = turn("TS education RE in 2022-23")
    monkeypatch.setenv("BUDGET_ALLOW_GEMINI", "1")
    provider = Mock(return_value=("ok", {"operation": action}))
    monkeypatch.setattr(gemini, "request_json", provider)
    result = turn(question, previous, gemini_planner=True)
    assert result["follow_up"] == previous["follow_up"] | {key: value}
    assert provider.call_count == 1 and provider.call_args.args[2] == {"question": question}


@pytest.mark.parametrize("response", [
    ("ok", {"operation": "advance"}), ("ok", {"operation": "rewind", "amount": 123}),
    ("ok", {"operation": "unknown"}), ("http_429", None),
])
def test_semantic_error_retains_context(monkeypatch, response):
    previous = turn("TS education RE in 2022-23")
    monkeypatch.setenv("BUDGET_ALLOW_GEMINI", "1")
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=response))
    result = turn("Can we roll that back a period?", previous, gemini_planner=True)
    assert result["route"] == "clarify" and result["follow_up"] == previous["follow_up"]
    assert not result["citations"]


def test_when_is_not_always_a_date():
    row = dict(role="programme", listing_only=False)
    phrase = "what is the purpose of analysing child deaths when looking for shortcomings in ap health services?"
    assert discovery_allowed(phrase) and permitted(phrase, row)
    for date in ("when did the review start?", "what is the purpose and when was it launched?"):
        assert not discovery_allowed(date) and not permitted(date, row)
