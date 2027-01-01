"""Edition routing is independent of fiscal coverage and optional local data."""
import pytest

from budget_intelligence import editions, planning
from budget_intelligence.answers import Assistant
from budget_intelligence.chroma import metadata
from budget_intelligence.retrieval import Plan, eligible, plan
from evaluation.publication_evaluation import CASES


@pytest.mark.parametrize("question", [q for q, a in CASES.items() if not a and "vaccines" not in q])
def test_unsupported_publications(question):
    assert plan(question).route == "abstain"


def test_edition_is_not_a_fiscal_claim():
    row = dict(state="AP", sector="health", family="survey", edition="2023-24",
               document_fy="2023-24", role="policy", listing_only=False)
    assert eligible(row, plan("AP Survey 2023-24 midwifery"))
    assert not eligible(row, Plan("retrieve", "AP", "health", "2023-24", "description"))
    assert not eligible(row, plan("AP Survey 2022-23 midwifery"))


@pytest.fixture
def expanded():
    if not editions.snapshot_path(editions.SNAPSHOT).exists():
        pytest.skip("Requires the reviewed local snapshot")
    return Assistant("bm25", expanded=True)


def test_edition_queries(expanded):
    for question, alias in CASES.items():
        result = expanded.planned_answer(question)
        if not alias:
            assert result["route"] == "abstain" and not result["citations"]
            continue
        citation, = result["citations"]
        assert citation["alias"] == alias
        assert citation["claim_period"] is None
        assert citation["title"] == result["label"]
        assert result["answer"] == expanded.index.rows[alias]["text"]
        if alias.startswith("ts-"):
            assert citation["document_fy"] is None and citation["publication_year"] == citation["edition"]
        else:
            assert citation["publication_year"] is None and citation["document_fy"] == citation["edition"]


def test_duplicate_alias_filters(expanded):
    result = expanded.answer("What did the AP 2022/23 Survey say about crop insurance?")
    alias = result["citations"][0]["alias"]
    index = expanded.index
    key = index.rows[alias]["canonical_alias"]
    assert key == index.rows["ap-survey-2021-22-p58"]["canonical_alias"]
    attrs = metadata(index)[index.keys.index(key)]
    assert attrs["survey_2021-22"] and attrs["survey_2022-23"]
    assert not any(k.startswith("fy_") for k in attrs)


@pytest.mark.parametrize("sector,page", [("health", 167), ("education", 165), ("agriculture", 61)])
def test_publication_background(expanded, monkeypatch, sector, page):
    monkeypatch.setattr(planning, "financial_facts", lambda: {
        ("TS", fy, sector, "actual"): dict(inr=1) for fy in planning.YEARS})
    rows = [dict(period="2023", value="1", state="TS", sector=sector)]
    result = planning.context("TS", sector, rows, assistant=expanded)
    assert result["policy"] is result["historical_policy"] is None
    assert result["publication_policy"]["physical_page"] == page
    assert result["policy_status"] == "publication context only"
