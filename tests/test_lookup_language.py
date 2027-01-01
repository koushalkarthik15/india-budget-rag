"""Equivalent wording may change routing, never the requested evidence scope."""
from unittest.mock import Mock

import pytest

from budget_intelligence import editions, gemini
from budget_intelligence.answers import Assistant
from budget_intelligence.query_planner import create_query_plan
from budget_intelligence.retrieval import discovery_plan

RICE = dict(intent="indicator", metric="rice_yield", state="AP")
HEALTH = dict(intent="financial", state="AP", sector="health", stage="RE", year="2021-22")


@pytest.mark.parametrize("question,reference", [
    ("Show IMR in AP for the 2022 calendar year", "AP IMR in calendar year 2022"),
    ("What was secondary dropout in TS for school year 2022-23?",
     "TS secondary dropout in school year 2022-23"),
])
def test_indicator_word_order(question, reference):
    app = Assistant("bm25")
    result = app.answer(question)
    assert result["route"] == "indicator"
    assert result == app.answer(reference)


@pytest.mark.parametrize("question,proposal,reference", [
    ("How much rice per hectare was recorded in Andhra Pradesh for the 2022-23 crop year?",
     RICE, "AP rice yield in crop year 2022-23"),
    ("Show the kilograms of rice per hectare in AP for crop year 2022-23.",
     RICE, "AP rice yield in crop year 2022-23"),
    ("I'm after Andhra Pradesh's revised health and family welfare estimate for 2021-22.",
     HEALTH, "AP health RE in 2021-22"),
    ("I’m looking for AP’s revised health estimate for FY 2021-22.",
     HEALTH, "AP health RE in 2021-22"),
])
def test_structured_equivalence(monkeypatch, question, proposal, reference):
    provider = Mock(return_value=("ok", proposal))
    monkeypatch.setattr(gemini, "request_json", provider)
    app = Assistant("bm25")
    expected = app.answer(reference)
    assert expected["citations"]
    assert app.answer(question) == expected
    result = app.planned_answer(question)
    assert result.pop("planning")["status"] == "ok"
    assert result == expected
    assert provider.call_args.args[2] == {"question": question}


@pytest.mark.parametrize("question,proposal", [
    ("How much rice per acre was recorded in AP for the 2022-23 crop year?", RICE),
    ("How many tonnes of rice per hectare in AP for crop year 2022-23?", RICE),
    ("How much rice per hectare in AP for school year 2022-23?", RICE),
    ("How much rice per hectare in AP for FY 2022-23?", RICE),
    ("How much rice per hectare in Guntur AP in crop year 2022-23?", RICE),
    ("How much money for rice per hectare in AP in crop year 2022-23?", RICE),
    ("I'm after Andhra Pradesh's revised rural health estimate for 2021-22.", HEALTH),
    ("I'm after AP's revised health estimate after 2021-22.", HEALTH),
    ("I'm after AP's revised health estimate for 2021-22.", HEALTH | {"stage": "BE"}),
])
def test_reject_unverified_qualification(monkeypatch, question, proposal):
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=("ok", proposal)))
    assert create_query_plan(question)[:2] == ("invalid_plan", None)
    if proposal.get("stage") != "BE":
        assert Assistant("bm25").answer(question)["route"] == "abstain"


def test_student_support_preserves_source(monkeypatch):
    if not editions.snapshot_path(editions.SNAPSHOT).exists():
        pytest.skip("Requires the expanded local corpus")
    q = "How is Telangana trying to discourage students from dropping out through help with tuition costs?"
    monkeypatch.setattr(gemini, "request_json", Mock(side_effect=AssertionError("unexpected request")))
    app = Assistant("bm25", expanded=True)
    result = app.planned_answer(q)
    source, = result["citations"]
    assert source["alias"] in {"ts-outlook-2022-p177", "ts-outlook-2023-p165"}
    assert result["answer"] == app.index.rows[source["alias"]]["text"]
    assert "fee reimbursement" in result["answer"] and "tuition" in result["limitation"]
    assert app.answer("What support for tuition fees does Telangana offer medical students only?")["route"] == "abstain"


@pytest.mark.parametrize("question", [
    "How much does Telangana spend on help with tuition costs?",
    "What is the cost of support for tuition fees in Telangana?",
    "Which Telangana students actually received help with tuition costs?",
    "How many students received assistance with tuition costs in Telangana?",
    "How effective is help with tuition costs in Telangana?",
])
def test_assistance_does_not_authorize_amounts_or_delivery(monkeypatch, question):
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=(
        "ok", dict(intent="discovery", state="TS", sector="education"))))
    assert discovery_plan(question) is None
    assert create_query_plan(question)[:2] == ("invalid_plan", None)
