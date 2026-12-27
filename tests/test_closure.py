from types import SimpleNamespace

from scraper.closure import edits, region, score
from scraper.structure import calculate


def test_boundaries_and_missing():
    word = dict(original_box=[9,0,11,2], box=[0,0,1,1])
    assert not region([word],1,0,0,10,2)
    assert region([word],1,10,0,20,2) == [word]
    label = dict(page="1",kind="money",expected="1 2 3 4",left="0",right="10 20 30 40",
                 top="0",bottom="2")
    result = dict(size=[760,20],words=[],cells=[],review=[])
    rows = list(score(1,dict(id="k",scope="ts"),result,[label]))
    assert len(rows)==4 and all(j["errors"]==1 and not j["selected"] for j in rows)


def test_distances():
    assert edits("7.5%", "75%")==1
    assert edits("శాఖ", "")==3
    assert edits("", "abc")==3


def test_restricted_formula():
    sheet = {"C67":SimpleNamespace(value=12),"E67":SimpleNamespace(value=3)}
    assert calculate(sheet, "=C67-E67")==9
    assert calculate(sheet, "=C67-E68") is None
    assert calculate(sheet, "=SUM(C67)") is None
