import sqlite3

import pytest

from scraper import evidence_validation as gate


def test_lookup():
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE facts(state,fy,sector,stage,inr,lineage,status)")
        insert = "INSERT INTO facts VALUES ('AP','2021-22','health_family','BE',100,'a','validated')"
        db.execute(insert)
        args = ("AP","2021-22","health_family")
        assert gate.lookup(db,*args,"BE")== (100,"a")
        for stage in ("RE","actual","budget"):
            with pytest.raises(ValueError):
                gate.lookup(db,*args,stage)
        with pytest.raises(ValueError):
            gate.lookup(db,"AP","2021-22","NHM","BE")
        db.execute(insert)
        with pytest.raises(ValueError):
            gate.lookup(db,*args,"BE")
    finally:
        db.close()


def test_passage_controls():
    text = "The state proposes improved school access."
    block = (0,0,100,50,text,0,0)
    class Page:
        number = 0
        def get_text(self, mode):
            return [block]
    link = dict(sha256="hash",url="https://example.gov.in/test",format="pdf",
                family="outcome_budget",state="andhra_pradesh",document_fy="2021-22",
                sector="shared",link_id="id",raw=dict(member="",root="hash"))
    plan = dict(page="1",block="0",role="policy",sector="education",printed="",
                anchor="The state",sha256=gate.p.sha(text.encode()))
    record = dict(page=1,sha256="hash",links=["id"],issue="",
                  blocks=[dict(box=list(block[:4]),text=text)])
    encoder = type("Encoder",(),{"encode":staticmethod(list)})
    row = gate.passage(link,plan,record,Page(),encoder)
    assert not row["numeric_use"] and not row["achievement_use"]
    for change in (dict(sha256="changed"),dict(page="2"),dict(role="guidance")):
        with pytest.raises(ValueError):
            gate.passage(link,plan|change,record,Page(),encoder)
    with pytest.raises(ValueError):
        gate.passage(link,plan,record|{"issue":"encoding_review"},Page(),encoder)
    with pytest.raises(ValueError):
        gate.passage(link,plan,record|{"blocks":[dict(box=[0,0,100,50],text="changed")]},Page(),encoder)
