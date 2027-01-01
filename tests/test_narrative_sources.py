import json
from unittest.mock import Mock

import pymupdf
import pytest

from acquisition import narrative_sources as sources
from acquisition.text_quality import classify, review_text
from budget_intelligence import planning
from budget_intelligence.answers import Assistant


@pytest.mark.parametrize("text,reason", [
    ("A readable policy description. " * 6, "native"),
    ("ప్రభుత్వ పాఠశాలలు " * 10, "native"),
    ("Short title", "sparse"), ("  ", "empty"),
    ("\ufffd" * 30, "missing_unicode"), ("\ue123" * 20, "private_use"),
    ("ab\x01cd" * 20, "control_codes"), ("(cid:10)" * 5, "cid_placeholders"),
    ("Ã© " * 10, "mojibake"), ("Z" * 25, "repeated_glyphs"),
    ("a b c " * 14, "fragmented_words"),
])
def test_text_quality(text, reason):
    assert classify(text) == reason


def test_ocr_is_optional_and_never_yields_native_evidence():
    page = Mock()
    page.get_text.return_value = "\ufffd" * 50
    assert review_text(page) == ("", "manual_review_required", "missing_unicode")
    page.get_textpage_ocr.assert_not_called()
    page.get_textpage_ocr.return_value.extractText.return_value = "ZZZZZZZZZZZZZZ\nNewborn care"
    assert review_text(page, "models") == ("Newborn care", "ocr_visual_review_required", "missing_unicode")
    page.get_textpage_ocr.side_effect = RuntimeError()
    assert review_text(page, "models") == ("", "ocr_failed", "missing_unicode")


@pytest.mark.parametrize("shade,reason", [(255, "blank_candidate"), (10, "image_or_vector")])
def test_empty_page_triage(shade, reason):
    page = Mock()
    page.get_text.return_value = ""
    page.get_pixmap.return_value.samples = bytes([shade])
    assert review_text(page)[2] == reason


def test_cached_only_never_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(sources.http, "transfer", lambda *args: pytest.fail("Network call"))
    assert sources.run(tmp_path, {"test": "https://example.gov.in"}, cached_only=True) == 1


def test_staging_and_cached_rerun(tmp_path, monkeypatch):
    def download(url, part):
        with pymupdf.open() as doc:
            doc.new_page().insert_text((30, 50), "Newborn care and crop insurance")
            part.write_bytes(doc.tobytes(no_new_id=True))
        return url

    provider = Mock(side_effect=download)
    monkeypatch.setattr(sources.http, "transfer", provider)
    urls = dict(a="https://example.gov.in/a", b="https://example.gov.in/b")
    assert sources.run(tmp_path, urls) == 0
    assert len(list(tmp_path.glob("*.pdf"))) == 1
    assert sources.run(tmp_path, urls) == 0
    assert provider.call_count == 2
    rows = [json.loads(s) for s in (tmp_path / "candidates.jsonl").read_text().splitlines()]
    assert len(rows) == 2
    assert all(r["status"] == "unverified" and r["document_fy"] is None for r in rows)
    next(tmp_path.glob("*.pdf")).write_bytes(b"changed")
    assert sources.run(tmp_path, urls) == 1
    assert provider.call_count == 2


def test_invalid_pdf_is_retryable(tmp_path, monkeypatch):
    def invalid(url, part):
        part.write_bytes(b"<html>error</html>")
        return url
    monkeypatch.setattr(sources.http, "transfer", invalid)
    assert sources.run(tmp_path, {"a": "https://example.gov.in/test"}) == 1
    assert not (tmp_path / "a.json").exists()
    assert not list(tmp_path.glob("*.pdf"))


def test_official_sources_only():
    for url in sources.SOURCES.values():
        sources.http.check_url(url)
    with pytest.raises(ValueError):
        sources.http.check_url(sources.http.AP_SURVEYS[0] + ".other")


def test_historical_context_is_separate():
    assistant = Assistant("bm25")
    for sector, alias in [("education", "TS21school"), ("agriculture", "TS21farm")]:
        row, relevance = planning.planning_background("TS", sector, assistant)
        assert row["alias"] == alias and row["document_fy"] == "2021-22"
        assert relevance == "related sector context"
    assert planning.planning_background("TS", "health", assistant) == (None, None)
    for sector in planning.TOPICS:
        row, relevance = planning.planning_background("AP", sector, assistant)
        assert row["document_fy"] == "2023-24" and relevance == "topic match"
