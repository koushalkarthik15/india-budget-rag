from itertools import product

import pytest
import yaml

from acquisition import mvp
from acquisition.render_check import reconcile


def test_render_inventory():
    pages = [dict(id=str(n), sha256=str(n), family=str(n),
                  split="dev" if n < 28 else "test") for n in range(48)]
    records = [dict(id=str(n), png_sha=str(n)) for n in range(48)]
    files = {p["id"] for p in pages}
    reconcile(pages, records, files)
    with pytest.raises(ValueError, match="inventory"):
        reconcile(pages, records, files - {"0"})
    with pytest.raises(ValueError, match="inventory"):
        reconcile(pages, records, files | {"extra"})
    pages[-1]["family"] = pages[0]["family"]
    with pytest.raises(ValueError, match="Split overlap"):
        reconcile(pages, records, files)
    records[-1]["png_sha"] = records[0]["png_sha"]
    with pytest.raises(ValueError, match="Duplicate"):
        reconcile(pages, records, files)


def test_scope_and_split():
    config = yaml.safe_load(mvp.CONFIG.read_text())
    assert config["states"] == ["andhra_pradesh", "telangana"]
    assert config["years"] == ["2021-22", "2022-23", "2023-24"]
    assert config["demands"] == {"education":"XII","health":"XVI","agriculture":"XXVII"}
    docs = [dict(scope=s, sector=k, start=y, kind="budget", sha256=s+k+y)
            for s,k,y in product(config["states"],config["demands"],config["years"])]
    docs.extend(dict(scope=s, sector="health", start="2021-22", kind="nhm",
                     status="review", sha256=str(n))
                for n,s in enumerate(["andhra_pradesh","telangana","telangana"]))
    pages = mvp.fixtures(docs)
    for key in ("sha256","family"):
        assert not ({p[key] for p in pages if p["split"] == "dev"} &
                    {p[key] for p in pages if p["split"] == "test"})
    assert sum(p["page"] == 10 for p in pages) == 18
    assert sum(p["task"] == "font_failure" for p in pages) == 1
    with pytest.raises(ValueError):
        mvp.fixtures(docs[:-1])


def test_lock_blocks_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(mvp, "BASE", tmp_path)
    (tmp_path / "lock.json").write_text("{}")
    for name in mvp.FILES:
        (tmp_path / name).write_text("changed")
    with pytest.raises(ValueError, match="drift"):
        mvp.process({}, False)
    with pytest.raises(ValueError, match="frozen"):
        mvp.freeze({})
