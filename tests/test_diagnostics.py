"""Trace the real planner decisions without making network calls."""
import io
import json
import logging
from unittest.mock import Mock

import pytest

from budget_intelligence import diagnostics, editions, gemini
from budget_intelligence.answers import Assistant
from budget_intelligence.conversation import FollowUp, resolve
from budget_intelligence.query_planner import create_query_plan


@pytest.fixture
def trace(monkeypatch):
    stream = io.StringIO()
    monkeypatch.setattr(diagnostics.logger, "handlers", [logging.StreamHandler(stream)])
    previous = diagnostics.logger.level
    diagnostics.logger.setLevel(logging.DEBUG)
    yield stream
    diagnostics.logger.setLevel(previous)


def description(**fields):
    return dict(dict(intent="narrative", state="TS", sector="health", kind="description"), **fields)


@pytest.mark.parametrize("question,state,sector", [
    ("What does Andhra Pradesh want to learn by reviewing deaths among children?", "AP", "health"),
    ("What support does Telangana describe for getting to a clinic during pregnancy without paying a fare?",
     "TS", "health"),
    ("How does Telangana propose to help students stay in class by easing fees?", "TS", "education"),
    ("Which department handles the no-premium crop insurance programme in AP?", "AP", "agriculture"),
])
def test_undated_description(monkeypatch, question, state, sector):
    raw = description(state=state, sector=sector)
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=("ok", raw)))
    status, plan, info = create_query_plan(question)
    assert status == "ok" and plan.intent == "discovery"
    assert plan.year is None and plan.kind is None
    assert info["proposed_intent"] == "narrative"
    assert info["adjusted_fields"] == ["intent", "kind"]


@pytest.mark.parametrize("question,fields", [
    ("How much did Telangana spend on health?", {}),
    ("Tell me about Telangana's latest health policies", {}),
    ("What was in the Telangana Outlook for health?", {}),
    ("What is the impact on Telangana health?", {}),
    ("What is the infant mortality rate in Telangana?", {}),
    ("What was the previous Telangana health policy?", {}),
    ("What programmes address health in AP?", {}),
    ("What programmes address Telangana education?", {}),
    ("What policies address Telangana health?", {"kind": "audit"}),
    ("What policies address Telangana health?", {"kind": "listing"}),
    ("What policies address Telangana health?", {"year": "2022-23"}),
    ("What policies address Telangana health?", {"stage": "actual"}),
])
def test_do_not_broaden(monkeypatch, question, fields):
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=("ok", description(**fields))))
    assert create_query_plan(question)[:2] == ("invalid_plan", None)


def test_preserve_explicit_period(monkeypatch):
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=("ok", description())))
    status, plan, _ = create_query_plan("What was the Telangana health policy in FY 2022-23?")
    assert status == "ok" and plan.intent == "narrative" and plan.year == "2022-23"


@pytest.mark.parametrize("question,fields,year,route", [
    ("What was Telangana health expenditure?", dict(intent="financial", sector="health", stage="actual"),
     "2022-23", "sql"),
    ("What was the infant mortality rate in Telangana?", dict(intent="indicator", metric="infant_mortality"),
     "2021", "indicator"),
])
def test_year_reply(monkeypatch, question, fields, year, route):
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=("ok", dict(fields, state="TS"))))
    app = Assistant("bm25")
    result = app.planned_answer(question)
    assert result["route"] == "clarify" and result["missing_fields"] == ["year"]
    assert not result["citations"]
    assert resolve(year, FollowUp(**result["follow_up"]), app)["route"] == route


def test_failed_plan_trace_excludes_sensitive_values(monkeypatch, trace):
    raw = description(kind="audit", topic="private phrase")
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=("ok", raw)))
    result = Assistant().planned_answer("Telangana private question")
    assert result["planning"]["plan"] is None
    log = trace.getvalue()
    assert "private" not in log
    events = [json.loads(line) for line in log.splitlines()]
    assert len({e["request_id"] for e in events}) == 1
    event = next(e for e in events if e["event"] == "planner")
    assert event["proposed_intent"] == "narrative" and event["reason"] == "missing:year"
    assert "topic" in event["proposed_fields"]


def test_retrieval_trace_and_support(monkeypatch, trace):
    if not editions.snapshot_path(editions.SNAPSHOT).exists():
        pytest.skip("Requires the reviewed local snapshot")
    question = "How does Telangana propose to help students stay in class by easing fees?"
    provider = Mock(return_value=("ok", dict(candidate=0, sentences=[0])))
    monkeypatch.setattr(gemini, "request_json", provider)
    result = Assistant("bm25", expanded=True).planned_answer(question, verify_evidence=True)
    assert result["route"] == "retrieve" and result["verification_status"] == "selected"
    log = trace.getvalue()
    assert question not in log and result["answer"] not in log
    events = [json.loads(line) for line in log.splitlines()]
    assert len({e["request_id"] for e in events}) == 1
    stages = {e["event"]: e for e in events}
    assert "planner" not in stages and provider.call_count == 1
    assert stages["verification_sources"]["aliases"][0] == result["citations"][0]["alias"]
    assert stages["retrieval"]["basis"] == "discovery"
    assert stages["verification"]["status"] == "selected"
    assert stages["cited_source"]["alias"] == result["citations"][0]["alias"]


def test_provider_retry_and_fallback(monkeypatch, trace):
    monkeypatch.setattr("budget_intelligence.query_planner.sleep", lambda _: None)
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=("http_429", None)))
    Assistant().planned_answer("TS health actual in 2023-24")
    events = [json.loads(line) for line in trace.getvalue().splitlines()]
    assert len({e["request_id"] for e in events}) == 1
    assert sum(e["event"] == "request_end" for e in events) == 1
    assert any(e["event"] == "planner_retry" for e in events)
    assert any(e["event"] == "planner" and e["fallback"] and e["attempts"] == 2 for e in events)


@pytest.mark.parametrize("question,state,sector", [
    ("What does AP offer farmers to insure livestock against theft?", "AP", "agriculture"),
    ("Which Telangana schemes cover hearing aids for schoolchildren?", "TS", "education"),
])
def test_unsupported_after_reconciliation(monkeypatch, trace, question, state, sector):
    if not editions.snapshot_path(editions.SNAPSHOT).exists():
        pytest.skip("Requires the reviewed local snapshot")
    provider = Mock(side_effect=[("ok", description(state=state, sector=sector)),
                                 ("ok", dict(candidate=-1, sentences=[]))])
    monkeypatch.setattr(gemini, "request_json", provider)
    result = Assistant("bm25", expanded=True).planned_answer(question, verify_evidence=True)
    assert result["planning"]["plan"]["intent"] == "discovery"
    assert result["route"] == "abstain" and not result["citations"]
    assert result["verification_status"] in {"unsupported", "no_candidates"}
    assert question not in trace.getvalue() and '"event": "retrieval"' in trace.getvalue()
