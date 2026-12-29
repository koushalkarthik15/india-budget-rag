from types import SimpleNamespace

import pytest

from budget_intelligence.chroma import ChromaIndex, metadata, scope_filter
from budget_intelligence.answers import Assistant
from budget_intelligence.retrieval import LexicalIndex, plan


def sample():
    rows = [dict(alias=alias, canonical_alias="kit", state="AP", sector="education",
                 document_fy=fy, listing_only=False, role="programme", physical_page=page,
                 numeric_use=False, achievement_use=False, url="https://example.org")
            for alias, fy, page in [("kit", "2022-23", 37), ("later", "2023-24", 40)]]
    rows.append(dict(rows[0], state="TS", canonical_alias="board", alias="board",
                     listing_only=True, sector="health"))
    entries = [dict(alias="kit", citations=["kit", "later"], text="student kit"),
               dict(alias="board", citations=["board"], text="medical board")]
    return LexicalIndex(entries, rows)


def test_metadata_preserves_years():
    kit, board = metadata(sample())
    assert kit["fy_2022-23"] and kit["fy_2023-24"]
    assert board["kind"] == "listing"
    assert "fy_2023-24" not in board
    assert {"fy_2023-24": True} in scope_filter(plan("AP student kit 2023-24"))["$and"]
    with pytest.raises(ValueError):
        scope_filter(plan("AP health expenditure in 2023-24"))


def test_cross_state_alias_rejected():
    corpus = sample()
    corpus.rows["later"]["state"] = "TS"
    with pytest.raises(ValueError, match="Conflicting"):
        metadata(corpus)


def test_scoped_answer_uses_exact_edition():
    assistant = Assistant("chroma")
    assistant.index = sample()
    assistant.dense = SimpleNamespace(scores=lambda question, scope: {"kit": 0.9})
    for fy, page in (("2022-23", 37), ("2023-24", 40)):
        question = f"AP student kit {fy}"
        hit, = assistant.search(question, plan(question))
        assert hit["physical_page"] == page
    question = "AP student kit 2021-22"
    with pytest.raises(ValueError, match="scope"):
        assistant.search(question, plan(question))


def test_structured_query_skips_chroma(monkeypatch):
    assistant = Assistant()
    assert assistant.method == "chroma"
    monkeypatch.setattr("budget_intelligence.answers.structured", lambda question, route: route)
    assert assistant.answer("What was AP health actual in 2022-23?") == "sql"
    assert assistant.dense is None


def test_query_distance_to_cosine():
    def query(**kwargs):
        assert kwargs["where"]["$and"][0] == {"state": "AP"}
        assert kwargs["query_embeddings"] == [[1, 0]]
        return {"ids": [["kit"]], "distances": [[0.25]]}

    index = ChromaIndex.__new__(ChromaIndex)
    index.keys = ("kit", "board")
    index.collection = SimpleNamespace(query=query)
    index.encoder = SimpleNamespace(encode=lambda *a, **kw: [[2, 0]])
    assert index.scores("kit", plan("AP student kit 2023-24")) == {"kit": 0.75}


def test_persistent_chroma(tmp_path):
    pytest.importorskip("chromadb")
    corpus = sample()
    calls = []

    def encode(texts, **kwargs):
        calls.append(texts)
        return [[1, 0], [0, 1]] if len(texts) == 2 else [[1, 0]]

    encoder = SimpleNamespace(encode=encode)
    first = ChromaIndex(corpus, encoder, "demo", path=tmp_path)
    second = ChromaIndex(corpus, encoder, "demo", path=tmp_path)
    assert first.created and not second.created
    assert calls == [list(corpus.texts)]
    scope = plan("AP student kit 2023-24")
    scores = second.scores("kit", scope)
    assert scores == pytest.approx({"kit": 1.0})
    hit, = corpus.candidates(scope, scores)
    assert hit["physical_page"] == 40 and hit["alias"] == "later"
    assert second.scores("kit", plan("AP student kit 2021-22")) == {}
    assert second.collection.count() == 2
    second.collection.update(ids=["kit"], metadatas=[{"kind": "audit"}])
    with pytest.raises(ValueError, match="Stored evidence"):
        ChromaIndex(corpus, encoder, "demo", path=tmp_path)
