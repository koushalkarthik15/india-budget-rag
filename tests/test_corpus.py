import json

import pytest

from scraper import corpus as c


def test_question_scope():
    ref = dict(state="TS",sector="health",role="policy",document_fy="2021-22")
    q = dict(ref,route="retrieve",alias="sample",expected="Guidance",question="What advice?")
    c.validate_questions({"sample":ref},[q])
    for bad in ([q,q],[],[dict(q,state="AP")],[dict(q,route="sql")],[dict(q,expected="")]):
        with pytest.raises(ValueError):
            c.validate_questions({"sample":ref},bad)


def test_frozen_questions():
    questions = c.p.read(c.DOC/"questions.csv")
    assert len(questions)==33
    assert len({j["alias"] for j in questions if j["route"]=="retrieve"})==24


def test_snapshot():
    if not (c.DEST/"retrieval.jsonl").exists():
        pytest.skip("Build local frozen corpus first")
    lock = json.loads((c.DOC/"freeze.json").read_text())
    for file,field in (("passages","sha256"),("retrieval","retrieval_sha256")):
        assert c.p.digest(c.DEST/(file+".jsonl"))==lock[field]
    rows = {r["alias"]:r for r in map(json.loads,(c.DEST/"passages.jsonl").read_text().splitlines())}
    groups = list(map(json.loads,(c.DEST/"retrieval.jsonl").read_text().splitlines()))
    assert len(rows)==24 and len(groups)==22
    assert sorted(k for g in groups for k in g["citations"])==sorted(rows)
    assert all(not r["numeric_use"] and not r["achievement_use"] for r in rows.values())
    assert len({(r["state"],r["sector"],r["document_fy"]) for r in rows.values()})==18
    assert sum(r["listing_only"] for r in rows.values())==3
    c.validate_questions(rows,c.p.read(c.DOC/"questions.csv"))
