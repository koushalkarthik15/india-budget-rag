from acquisition.benchmark import accounts
from acquisition.evidence_queue import links


def test_multipart_requires_both():
    slots = {"karnataka-358:2024-25:all", "karnataka-359:2024-25:I",
             "karnataka-359:2024-25:II/part1"}
    assert accounts("karnataka", "2024-25", slots) == {"karnataka-359:2024-25:II/part2"}


def test_index_scope():
    html = b'''<a href="/ROP-2024-26.zip">ROP</a>
               <a href="https://example.com/2024-26.zip">foreign</a>
               <a href="/ROP-2018-19.zip">old</a>'''
    assert list(links("https://nhm.gov.in/", html)) == ["https://nhm.gov.in/ROP-2024-26.zip"]


def test_resume_and_verify(tmp_path, monkeypatch):
    from acquisition import evidence_queue as p
    monkeypatch.setattr(p, "OUT", tmp_path)
    monkeypatch.setattr(p, "legacy", lambda: ({}, {}))
    p.save(tmp_path / "queue.csv", [dict(url="https://nhm.gov.in/test.pdf")])
    path = tmp_path / "test.pdf"
    path.write_bytes(b"fixture")
    monkeypatch.setattr(p, "fetch", lambda url, known: (url, p.digest(path), str(path), 1))
    assert p.run(False, None) == 0
    path.write_bytes(b"changed")
    assert p.run(False, None) == 0
    assert p.run(True, None) == 1
def test_tn_override_is_specific(monkeypatch):
    from acquisition import evidence_queue as p
    import pytest

    urls = []
    def stop(url, path):
        urls.append(url)
        raise ValueError("stop before transfer")

    monkeypatch.setattr(p, "transfer", stop)
    approval = p.TN_LISTED.replace("/PIP-", "/ROP-")
    for url in [p.TN_LISTED, approval]:
        with pytest.raises(ValueError, match="stop before transfer"):
            p.fetch(url, None)
    assert urls == [p.TN_PLAN, approval]


def test_nested_member_audit():
    import io
    import zipfile
    from acquisition.archive_audit import scan

    inner, outer = io.BytesIO(), io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("../unsafe.pdf", b"sample")
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("nested.zip", inner.getvalue())
    parent, child = scan(outer, "source", "container", [4096])
    assert child["parent"] == parent["sha256"]
    assert child["flags"] == "path"
