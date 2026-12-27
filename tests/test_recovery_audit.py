import json

import pytest

from scraper import recovery_audit as audit


def test_reconcile_export(tmp_path, monkeypatch):
    monkeypatch.setattr(audit.r, "ROOT", tmp_path)
    job = dict(key="abc-1", scope="ap", reason="sample")
    audit.p.save(tmp_path / "report.csv", [dict(job, state="review", cw="0", review="",
                                               words=1, crops=1, conflicts=1)])
    crop = dict(box=[3,5,37,25], whole="75%", status="disagreement")
    results = {"abc-1":dict(size=[100,100], cw=0, review=[], windows=1, cells=[crop],
                           words=[dict(text="75%", confidence=50, box=[10,10,30,20])])}
    export = tmp_path / "cells.jsonl"
    export.write_text(json.dumps(dict(job, **crop, approved=False)))
    audit.reconcile([job], results)
    export.write_text(json.dumps(dict(job, **crop, approved=True)))
    with pytest.raises(ValueError):
        audit.reconcile([job], results)
    results["abc-1"]["cells"] = []
    with pytest.raises(ValueError):
        audit.reconcile([job], results)
