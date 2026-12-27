import hashlib

import pytest

from budget_intelligence.retrieval import LexicalIndex, eligible, plan, tokens, verified_text
from evaluation.retrieval_evaluation import evaluate


def passage(alias, year, page):
    return dict(alias=alias, canonical_alias="first", document_fy=year, physical_page=page,
                state="AP", sector="education", role="programme", listing_only=False,
                numeric_use=False, achievement_use=False, url="https://example.org/" + alias,
                text="Exact edition " + alias)


def example():
    rows = [passage("first", "2021-22", 5), passage("later", "2022-23", 9)]
    entries = [dict(alias="first", citations=["first", "later"], text="student kit")]
    for alias in ("books", "uniforms"):
        rows.append(dict(passage(alias, "2023-24", 1), canonical_alias=alias))
        entries.append(dict(alias=alias, citations=[alias], text=alias))
    return entries, rows


def test_resolve_edition():
    index = LexicalIndex(*example())
    question = "AP student kit 2022-23"
    result, = index.candidates(plan(question), index.scores(question))
    assert (result["physical_page"], result["text"]) == (9, "Exact edition later")
    assert not index.candidates(plan(question), index.scores("unrelated"))
    assert not index.candidates(plan("TS student kit 2022-23"))


def test_no_gold_leakage():
    index = LexicalIndex(*example())
    q = dict(question="AP education glaciers 2022-23", expected="student kit", route="retrieve",
             alias="later", document_fy="2022-23", state="AP", sector="education", role="programme")
    report = evaluate(index, [q])
    assert report["correct_routes"] == 1
    assert report["correct_dispositions"] == 0
    assert report["ranking"]["scoped_rank"]["mrr"] == 0


def test_reject_alias_drift():
    entries, rows = example()
    rows[1]["canonical_alias"] = "other"
    with pytest.raises(ValueError):
        LexicalIndex(entries, rows)


def test_freeze(tmp_path):
    path = tmp_path / "sample"
    path.write_bytes(b"original\r\n")
    digest = hashlib.sha256(b"original\n").hexdigest()
    assert verified_text(path, digest) == "original\n"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        verified_text(path, digest)


def test_roles():
    row = passage("first", "2021-22", 1)
    row["listing_only"] = True
    assert eligible(row, plan("What is listed in AP education 2021-22?"))
    assert not eligible(row, plan("Why AP education 2021-22?"))
    row.update(listing_only=False, role="audit")
    assert eligible(row, plan("AP school audit 2021-22"))
    assert not eligible(row, plan("AP education policy 2021-22"))


@pytest.mark.parametrize("question, route", [
    ("AP health expenditure 2022-23", "sql"),
    ("TS rice yield 2022-23", "indicator"),
    ("AP IMR 2021", "indicator"),
    ("AP health 2024-25", "abstain"),
    ("AP and TS health 2022-23", "abstain"),
    ("AP health 2021-22 and 2022-23", "abstain"),
    ("Did AP achieve health targets in 2021-22?", "abstain"),
    ("Telangana expenditure on Rythu Bima 2022-23", "abstain"),
])
def test_routes(question, route):
    assert plan(question).route == route


def test_normalization():
    assert tokens("Bhima schools rates TIMS") == tokens("Bima school rate TIMS")

