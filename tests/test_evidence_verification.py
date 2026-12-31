from unittest.mock import Mock

import pytest

from budget_intelligence import gemini
from budget_intelligence.answers import Assistant
from budget_intelligence.evidence_verification import verify
from evaluation.language_evaluation import references
from evaluation.narrative_evaluation import cases, scope_for


@pytest.fixture(scope="module")
def rows():
    return references()["retrieve"]


def test_benchmark_inventory(rows):
    questions = cases()
    assert len(questions) == 30
    supported = [q for q in questions if q["alias"]]
    assert len(supported) == 20
    for case in supported:
        assert case["anchor"].casefold() in rows[case["alias"]]["text"].casefold()


def test_select_second_and_filter_scope(rows, monkeypatch):
    provider = Mock(return_value=("ok", {"candidate": 1, "sentences": [0]}))
    monkeypatch.setattr(gemini, "request_json", provider)
    client = Assistant("bm25")
    row = rows["TS21insurance"]
    monkeypatch.setattr(client, "search", lambda *_: [rows["AP23education"], rows["TS21farm"], row])
    result = client.answer("Which Telangana families was Rythu Bhima meant for in 2021-22?",
                           verify_evidence=True)
    assert result["answer"] == row["text"]
    assert result["citations"][0]["alias"] == row["alias"]
    assert len(provider.call_args.args[2]["candidates"]) == 2
    assert "url" not in provider.call_args.args[2]["candidates"][0]


@pytest.mark.parametrize("index,indices", [(True, [0]), (-1, [1]), (1, [0]), (0, []),
                                            (0, [True]), (0, [0, 0]), (0, [99])])
def test_invalid_selections(rows, monkeypatch, index, indices):
    row = rows["AP23education"]
    monkeypatch.setattr(gemini, "request_json", lambda *_: (
        "ok", {"candidate": index, "sentences": indices}))
    assert verify("What school supplies?", scope_for(row), [row]) == ("invalid_selection", None, None)


@pytest.mark.parametrize("question", [
    "How many school kits?", "Did kits improve attendance?", "How much was spent?",
    "What did physical page 999 list?", "Which children received supplies?",
])
def test_hard_stop_before_transmission(rows, monkeypatch, question):
    monkeypatch.setattr(gemini, "request_json", lambda *_: pytest.fail("Remote call"))
    row = rows["AP23education"]
    assert verify(question, scope_for(row), [row])[0] == "blocked"


def test_refusal_overrides_local_match_and_outage_preserves_it(monkeypatch):
    q = "What school supplies did AP describe in 2023-24?"
    client = Assistant("bm25")
    assert client.answer(q)["route"] == "retrieve"
    provider = Mock(side_effect=[("ok", {"candidate": -1, "sentences": []}), ("http_429", None)])
    monkeypatch.setattr(gemini, "request_json", provider)
    assert client.answer(q, verify_evidence=True)["route"] == "abstain"
    result = client.answer(q, verify_evidence=True)
    assert result["route"] == "retrieve" and result["verification_status"] == "http_429"


@pytest.mark.parametrize("alias", ["TS23education", "TS23seed"])
def test_audit_and_listing_are_indivisible(rows, alias):
    assert gemini.source_sentences(rows[alias]) == [rows[alias]["text"]]
