from acquisition.adjudicate import review
from acquisition.catalog import normalize


def test_later_nhm_cycle_does_not_extend_window():
    raw = dict(scope="AP", sector="health", kind="nhm", start="2022-23", end="2023-24",
               member="book.xlsx", path="bundle.zip", url="https://nhm.gov.in/test.zip",
               root="b"*64, sha256="43819498"+"0"*56, status="review",
               restriction="Sheet1 (2)!B3:J6")
    rows = list(normalize([raw]))
    decision, = review(rows)
    assert rows[0]["programme_cycle"] == "2024-26"
    assert rows[0]["document_fy"] is None
    assert rows[0]["window_end_inclusive"] == 2024
    assert rows[0]["raw"] == raw
    assert "prior_review" in rows[0]["review"]
    assert not rows[0]["approved"]
    assert decision["locator"].startswith("Sheet1")


def test_state_specific_reply_pages():
    raw = dict(sector="health", kind="table", start="2021-22", end="2023-24",
               member="", path="doc.pdf", url="https://sansad.in/AU910_IsiqoO.pdf",
               root="b"*64, sha256="b"*64, status="stored", restriction="pp7-10")
    rows = list(normalize([dict(raw, scope=s) for s in ("AP", "TS")]))
    ap, ts = review(rows)
    assert ap["link_id"] != ts["link_id"]
    assert "dashes" in ap["remaining"]
    assert "8,10" in ts["locator"]
    assert all(not row["approved"] for row in rows)
