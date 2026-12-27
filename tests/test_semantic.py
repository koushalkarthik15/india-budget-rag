import sys
from types import SimpleNamespace

import numpy as np
import pytest

from budget_intelligence.retrieval import LexicalIndex
from budget_intelligence.semantic import QUERY_PREFIX, SemanticIndex, fuse, unit_vectors
from evaluation.semantic_evaluation import compare


class Encoder:
    def __init__(self):
        self.calls = []

    def encode(self, texts, **kwargs):
        self.calls.append(texts)
        if len(texts) == 1:
            assert texts[0].startswith(QUERY_PREFIX)
            return [[0, 5]]
        return [[1, 0], [0, 2], [3, 4]]


class ExactIndex:
    """Minimal inner product test double for the offline base environment."""
    def __init__(self, dimension):
        self.d = dimension
        self.ntotal = 0

    def add(self, vectors):
        assert vectors.dtype == np.float32 and vectors.flags.c_contiguous
        self.ntotal += len(vectors)
        self.vectors = vectors

    def search(self, queries, size):
        assert size == self.ntotal
        scores = queries @ self.vectors.T
        order = np.argsort(-scores)
        return np.take_along_axis(scores, order, axis=1), order


def example():
    entries = [dict(alias=a, text=t, citations=[a]) for a, t in
               zip("abc", ("schools", "mortality", "harvest"), strict=True)]
    entries[1]["citations"].append("later")
    rows = [dict(alias=a, canonical_alias=a, role="policy", state="AP", sector="health",
                 document_fy="2021-22", physical_page=1, url="https://example.org",
                 listing_only=False, numeric_use=False, achievement_use=False) for a in "abc"]
    rows.append(dict(rows[1], alias="later", document_fy="2022-23", physical_page=7))
    return LexicalIndex(entries, rows)


def check_search():
    corpus = example()
    encoder = Encoder()
    dense = SemanticIndex(corpus, encoder)
    questions = [dict(question="AP health wellbeing in 2022-23", route="retrieve", alias="later",
                      state="AP", sector="health", document_fy="2022-23", role="policy")]
    results = compare(corpus, dense, questions)
    assert results["bm25"]["correct_dispositions"] == 0
    for method in ("semantic", "hybrid"):
        assert results[method]["details"][0]["hits"] == ["later"]
        assert results[method]["ranking"]["global_rank"]["hit_at_1"] == 1
    assert encoder.calls == [list(corpus.texts), [QUERY_PREFIX + questions[0]["question"]]]
    assert dense.scores("example") == pytest.approx({"a": 0, "b": 1, "c": 0.8})
    assert dense.index.ntotal == 3


def test_query_isolation_and_aliases(monkeypatch):
    monkeypatch.setitem(sys.modules, "faiss", SimpleNamespace(IndexFlatIP=ExactIndex))
    check_search()


def test_real_faiss():
    pytest.importorskip("faiss")
    check_search()


def test_rrf_ties_and_missing_hits():
    lexical = dict(b=2, a=2, c=0)
    dense = dict(c=1, b=0, a=0.1)
    assert fuse(lexical, dense, depth=1) == {"a": 1 / 61, "b": 0, "c": 1 / 61}
    assert fuse(lexical, dense)["a"] == pytest.approx(1 / 61 + 1 / 62)
    with pytest.raises(ValueError):
        fuse(lexical, {"b": 1})


@pytest.mark.parametrize("vectors", [[[0, 0]], [[np.nan]], [[np.inf]], [1], [[1], [1]]])
def test_reject_invalid_vectors(vectors):
    with pytest.raises(ValueError):
        unit_vectors(vectors, 1)
