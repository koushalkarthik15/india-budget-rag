import json
from types import SimpleNamespace

import pytest
import requests

from budget_intelligence import gemini
from budget_intelligence.answers import Assistant, supported

ROW = dict(text="A training plan was suggested. Short courses use IT platforms.",
           role="policy", listing_only=False, context=[], state="TS", sector="health",
           alias="demo", id="id", document_fy="2021-22", physical_page=3, printed_page=None,
           source_sha256="digest", archive_member="guide.pdf", archive_sha256="archive",
           url="https://example.org", family="guide")
QUESTION = "Which health training courses in Telangana in 2021-22?"


@pytest.fixture
def assistant(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=test-key")
    client = Assistant(gemini=True)
    monkeypatch.setattr(client, "search", lambda *args: [ROW])
    monkeypatch.setattr(requests, "post", lambda *a, **kw: pytest.fail("Unexpected network call"))
    return client


def mock_response(monkeypatch, output):
    def post(url, **kwargs):
        assert url.endswith(":generateContent") and "test-key" not in url
        assert kwargs["headers"]["x-goog-api-key"] == "test-key"
        assert kwargs["allow_redirects"] is False
        data = json.loads(kwargs["json"]["contents"][0]["parts"][0]["text"])
        assert set(data) == {"question", "context", "sentences"}
        assert data["question"] == QUESTION
        candidate = {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(output)}]}}
        return SimpleNamespace(status_code=200, json=lambda: {"candidates": [candidate]})
    monkeypatch.setattr(requests, "post", post)


def test_gemini_selects_only_supported_text(assistant, monkeypatch):
    mock_response(monkeypatch, {"sentences": [1]})
    result = assistant.answer(QUESTION)
    assert result["answer"] == "Short courses use IT platforms."
    assert result["citations"][0]["archive_member"] == "guide.pdf"
    assert result["passage"] == ROW["text"]


@pytest.mark.parametrize("output", [{"sentences": [-1]}, {"sentences": [True]},
                                    {"sentences": [5]}, {"sentences": [0], "url": "fake"}])
def test_invalid_generation_falls_back(assistant, monkeypatch, output):
    mock_response(monkeypatch, output)
    result = assistant.answer(QUESTION)
    assert result["gemini_status"] == "invalid_selection"
    assert result["answer"] == ROW["text"]


def test_model_abstention(assistant, monkeypatch):
    mock_response(monkeypatch, {"sentences": []})
    assert assistant.answer(QUESTION)["route"] == "abstain"


def test_missing_key(assistant, tmp_path):
    (tmp_path / ".env").write_text("")
    assert assistant.answer(QUESTION)["gemini_status"] == "missing_key"


def test_timeout(assistant, monkeypatch):
    def timeout(*args, **kwargs):
        raise requests.Timeout()
    monkeypatch.setattr(requests, "post", timeout)
    assert assistant.answer(QUESTION)["gemini_status"] == "request_failed"


def test_no_external_calls(assistant, monkeypatch):
    assert assistant.answer("What health vaccines in Telangana in 2021-22?")["route"] == "abstain"
    assert assistant.answer("How much did Telangana spend on Rythu Bhima in 2021-22?")["route"] == "abstain"
    monkeypatch.setattr("budget_intelligence.analytics.answer", lambda q: dict(
        state="TS", sector="health_family", fy="2021-22", stage="actual", crore="10", citations=["cell"]))
    assert "INR 10 crore" in assistant.answer("TS health actual in 2021-22")["answer"]
    assistant.gemini = False
    assert assistant.answer(QUESTION)["answer"] == ROW["text"]


def test_reject_wrong_page():
    assert not supported("What health training on physical page 7?", ROW)
