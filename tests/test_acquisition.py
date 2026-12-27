"""Offline tests; all generated evidence lives in pytest temporary directories."""

import json
from argparse import Namespace
from unittest.mock import MagicMock

import pymupdf as fitz
import pytest

from acquisition import __main__ as app, http
from acquisition.sources import account_links, plan, components, overrides


@pytest.mark.parametrize(
    "title,file,volume",
    [
        ("Finance Accounts Vo II", "a.pdf", "II"),
        ("Finance Accounts", "account-report-Vol-II-Eng.pdf", "II"),
        ("Finance Accounts Vol _I 2023_24", "a.pdf", "I"),
        ("Finance_Accts_Vol_II_22_23", "a.pdf", "II"),
        ("FA_2021_22_VOL1", "a.pdf", "I"),
        ("Finance Accounts-VoI II-Part 2", "a.pdf", "II/2"),
        ("Finance Accounts Volume-II, Part-I", "a.pdf", "II/1"),
    ],
)
def test_label_variants(title, file, volume):
    html = f'<div class="accTrigger">2023 - 24</div><li><h5>{title}</h5><a href="/uploads/state_accounts_report/{file}"></a></li>'
    assert set(account_links(html, "https://cag.gov.in", True)) == {("2023-24", volume)}


def test_signed_bucket_only():
    src = "https://www.agriwelfare.gov.in/Documents/AR_Eng_2024_25.pdf"
    url = "https://storage.googleapis.com/moa-agriwelfare-bucket/public/Documents/AR_Eng_2024_25.pdf?X-Goog-Signature=SECRET"
    http.check_url(url, src)
    for invalid, origin in [
        (url, ""),
        (url.replace("moa-", "other-"), src),
        (url.replace("2024", "2025"), src),
    ]:
        with pytest.raises(ValueError):
            http.check_url(invalid, origin)
    assert "SECRET" not in http.redact("Error " + url)


def test_migration_and_parts(tmp_path, monkeypatch):
    import sqlite3

    slots = [s for s in plan() if s[0] == "karnataka-359:2023-24:II"]
    assert len(list(components(plan()))) == 77
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app, "plan", lambda: slots)
    app.ROOT.mkdir(parents=True)
    args = Namespace(command="status", limit=None, refresh=False)
    # Seed the original single-volume event before the first migrated run.
    monkeypatch.setattr(app, "components", lambda s: s)
    monkeypatch.setattr(app, "SPLIT", set())
    app.run(args)
    db = sqlite3.connect(app.ROOT / "registry.sqlite")
    db.row_factory = sqlite3.Row
    app.record(
        db,
        slots[0],
        "verified",
        "https://cag.gov.in/a-Part-I-Finance-Accounts-Vol-II-x.pdf",
        ("url", "sha1", "path1", 12),
    )
    monkeypatch.setattr(app, "components", components)
    monkeypatch.setattr(app, "SPLIT", {slots[0][0]})
    app.run(args)
    first, second = components(slots)
    assert app.latest(db)[first[0]]["sha256"] == "sha1"
    assert app.report(db, slots)["verified"] == 0
    app.record(db, second, "verified", "url", ("url", "sha1", "path1", 12))
    assert app.report(db, slots)["verified"] == 0
    app.record(db, second, "verified", "url", ("url", "sha2", "path2", 13))
    assert app.report(db, slots)["verified"] == 1
    db.close()


def test_plan():
    slots = list(plan())
    assert len(slots) == len({s[0] for s in slots}) == 75
    assert sum(fy == "2024-25" and vol != "pdf" for _, _, fy, vol in slots) == 15


def test_account_links():
    a = '<a href="/uploads/state_accounts_report/a.pdf">view</a>'
    html = (
        '<div class="accTrigger">2024 - 25</div><li><h5>Finance Accounts Vol-II</h5>'
        + a
        + a
        + "</li>"
    )
    assert account_links(html, "https://cag.gov.in", True) == {
        ("2024-25", "II"): {"https://cag.gov.in/uploads/state_accounts_report/a.pdf"}
    }
    assert ("2021-22", "all") in account_links(
        "<h5>2021 - 22</h5>" + a, "https://cag.gov.in", False
    )
    assert not account_links(a, "https://cag.gov.in", True)


def test_redirect_scope():
    with pytest.raises(ValueError):
        http.check_url("https://cag.gov.in.example.com/file")


def test_replacements_and_limits(tmp_path, monkeypatch):
    links = overrides()
    assert {
        "KL21",
        "KL22",
        "TN21",
        "TN22",
        "TN23",
        "TN24",
        "TN25",
        "HDI",
    } <= links.keys()
    for url in links.values():
        http.check_url(url)
    assert "IB-" in links["TN21"]
    assert http.redact(links["KL21"]) == links["KL21"]
    response = MagicMock()
    response.__enter__.return_value = response
    response.status_code = 200
    response.headers = {"Content-Length": "358246889"}
    monkeypatch.setattr(http, "get", lambda *args: response)
    with pytest.raises(ValueError, match="200 MiB"):
        http.transfer("test", tmp_path / "part")


def test_local_import(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for folder in ("objects", "partial", "inbox", "review"):
        (app.ROOT / folder).mkdir(parents=True)
    src = app.ROOT / "inbox" / "PAB.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((40, 60), "Telangana Samagra Shiksha PAB 2024-25")
        doc.save(src)
    with fitz.open() as wrong:
        wrong.new_page().insert_text((40, 60), "Ladakh Samagra Shiksha PAB 2024-25")
        wrong.save(tmp_path / "wrong.pdf")
    with pytest.raises(ValueError):
        app.inspect_pdf(tmp_path / "wrong.pdf", "PAB")
    result = app.acquire("PAB", "manual:PAB", ({}, {}))
    assert result[1] == http.digest(src) and result[3] == 1
    ka = app.ROOT / "inbox" / app.INBOX[app.KA_PART]
    ka.write_bytes(src.read_bytes())
    with pytest.raises(ValueError, match="Unreviewed Karnataka"):
        app.acquire(app.KA_PART, f"manual:{app.KA_PART}", ({}, {}))
    assert ka.is_file()


def test_partial(tmp_path, monkeypatch):
    part = tmp_path / "test.part"
    part.write_bytes(b"abc")
    part.with_suffix(".etag").write_text('"strong"')
    response = MagicMock()
    response.__enter__.return_value = response
    response.status_code = 206
    response.headers = {"ETag": '"strong"', "Content-Range": "bytes 3-5/6"}
    response.iter_content.return_value = [b"def"]
    get = MagicMock(return_value=response)
    monkeypatch.setattr(http, "get", get)
    http.transfer("https://cag.gov.in", part)
    assert get.call_args.args[1]["Range"] == "bytes=3-"
    assert part.read_bytes() == b"abcdef"


def test_run_resume_verify(tmp_path, monkeypatch):
    slots = [s for s in plan() if s[3] == "pdf"][:2]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app, "plan", lambda: slots)
    for d in ["objects", "partial", "review"]:
        (app.ROOT / d).mkdir(parents=True)
    with fitz.open() as doc:
        doc.new_page()
        pdf = doc.tobytes()

    def fake(url, path):
        path.write_bytes(pdf)
        return url

    transfer = MagicMock(side_effect=fake)
    monkeypatch.setattr(app, "transfer", transfer)
    args = Namespace(command="run", refresh=False, limit=1)
    assert app.run(args) == 2
    args.limit = None
    assert app.run(args) == 0
    assert app.run(args) == 0
    assert transfer.call_count == 2
    args.command = "verify"
    app.run(args)
    assert json.loads((app.ROOT / "summary.json").read_text())["verified"] == 2
    (obj,) = list((app.ROOT / "objects").iterdir())
    obj.write_bytes(b"<html>")
    assert app.run(args) == 2
    assert json.loads((app.ROOT / "summary.json").read_text())["verified"] == 0
    with pytest.raises(ValueError):
        app.inspect_pdf(obj)
