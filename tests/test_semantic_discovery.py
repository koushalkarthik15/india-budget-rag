"""Controlled planner and verifier responses, using real reviewed evidence."""
from unittest.mock import Mock

import pytest

from budget_intelligence import editions, gemini
from budget_intelligence.answers import Assistant
from budget_intelligence.query_planner import create_query_plan

QUESTION = "How does Telangana aim to keep babies alive through their first birthday?"
PLAN = dict(intent="discovery", state="TS", sector="health", topic="infant mortality")


@pytest.fixture
def assistant():
    if not editions.snapshot_path(editions.SNAPSHOT).exists():
        pytest.skip("Requires the reviewed local snapshot")
    return Assistant("bm25", expanded=True)


@pytest.mark.parametrize("question,changes", [
    ("How much is Telangana spending on babies?", {}),
    ("What has Telangana achieved for babies?", {}),
    ("What initiatives in Telangana in 2022?", {}),
    ("What does the Telangana Outlook say about babies?", {}),
    ("What is the policy in AP and Telangana?", {}),
    ("Which programmes address school dropouts in Telangana?", {}),
    ("What is planned for babies?", {}),
    (QUESTION, {"state": "AP"}),
    (QUESTION, {"topic": "AP infant mortality"}),
    (QUESTION, {"topic": "infant mortality 2023"}),
    (QUESTION, {"topic": "school dropout"}),
    (QUESTION, {"year": "2022-23"}),
    (QUESTION, {"kind": "listing"}),
    (QUESTION, {"topic": ""}),
    (QUESTION, {"topic": None, "state": None}),
    (QUESTION, {"topic": None, "sector": None}),
    ("Which initiatives address school dropouts in Telangana?", {"topic": None}),
])
def test_invalid_scope(monkeypatch, question, changes):
    monkeypatch.setattr(gemini, "request_json", Mock(return_value=("ok", PLAN | changes)))
    status, query, _ = create_query_plan(question)
    assert status == "invalid_plan" and query is None


@pytest.mark.parametrize("topic", ["infant mortality", None])
@pytest.mark.parametrize("question", [QUESTION, "What initiatives in Telangana aim to keep newborn babies alive?"])
def test_paraphrase(monkeypatch, assistant, question, topic):
    query = PLAN.copy()
    if topic is None:
        del query["topic"]
    search = Mock(wraps=assistant.search)
    monkeypatch.setattr(assistant, "search", search)
    def respond(prompt, schema, payload):
        assert payload["question"] == question
        if "candidates" not in payload:
            return "ok", query
        candidates = payload["candidates"]
        assert 1 <= len(candidates) <= 3
        index = next(i for i, row in enumerate(candidates) if "KCR Kit" in row["sentences"][0])
        return "ok", dict(candidate=index, sentences=[0])

    monkeypatch.setattr(gemini, "request_json", respond)
    assert assistant.answer(question)["route"] == "abstain"
    result = assistant.planned_answer(question, verify_evidence=True)
    assert result["planning"]["plan"] == query
    assert search.call_args.args[0] == (f"{question} {topic}" if topic else question)
    if question == QUESTION and topic is None:
        # This BM25 query has no lexical overlap. Never invent a candidate.
        assert result["verification_status"] == "no_candidates"
        assert result["route"] == "abstain" and not result["citations"]
        return
    assert result["verification_status"] == "selected"
    citation, = result["citations"]
    assert citation["alias"] == "ts-outlook-2023-p167" and citation["claim_period"] is None
    assert result["answer"] == assistant.index.rows[citation["alias"]]["text"]


@pytest.mark.parametrize("response", [
    ("ok", dict(candidate=-1, sentences=[])), ("http_503", None),
    ("ok", dict(candidate=99, sentences=[0])), ("ok", None),
])
def test_ranking_alone_never_authorizes_answer(assistant, monkeypatch, response):
    provider = Mock(side_effect=[("ok", PLAN), response])
    monkeypatch.setattr(gemini, "request_json", provider)
    result = assistant.planned_answer(QUESTION, verify_evidence=True)
    assert provider.call_count == 2
    assert result["route"] == "abstain" and not result["citations"]


def test_planning_only_keeps_passages_local(assistant, monkeypatch):
    provider = Mock(return_value=("ok", PLAN))
    monkeypatch.setattr(gemini, "request_json", provider)
    result = assistant.planned_answer(QUESTION)
    assert provider.call_count == 1 and provider.call_args.args[2] == {"question": QUESTION}
    assert result["route"] == "abstain"
