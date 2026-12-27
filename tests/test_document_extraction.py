import io
import zipfile

import openpyxl
import pymupdf
import pytest

from scraper.extraction_audit import cells, digits


def test_digit_agreement_is_not_exact_accuracy():
    assert digits("7.5%") == digits("75%")
    label = dict(row="target", x1=100, x2=200, y=20, values="7.5% 10.0%")
    words = [dict(text="75%", box=[90,10,110,30]), dict(text="10.0%", box=[185,10,215,30]),
             dict(text="7.5%", box=[90,50,110,70])]
    a,b = cells(label,words,920)
    assert not a["exact"] and a["digits"]
    assert b["exact"]

from scraper.document_extraction import allowed_cell, excel, issue, pdf, word


def test_excel_window_and_formula():
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Sheet1 (2)"
    sheet["B3"], sheet["J6"], sheet["K5"], sheet["M5"] = "id", "=1+1", 100, "HMIS"
    sheet["C7"] = "outside"
    buf = io.BytesIO()
    book.save(buf)
    rows = list(excel(buf.getvalue(), "43819498"))
    assert [r["cell"] for r in rows] == ["B3","M5","J6"]
    assert rows[-1]["issue"] == "formula_review"
    assert rows[-1]["cached"] is None
    assert not allowed_cell("9d5c1b2e", 3, 4)
    assert allowed_cell("9d5c1b2e", 3, 6)
    with pytest.raises(ValueError):
        allowed_cell("unknown", 3, 6)


def test_word_runs():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", """<document xmlns="urn:word"><body>
          <tbl><tr><tc><p><r><t>Achieve</t></r><r><t>ment</t></r></p></tc></tr></tbl>
        </body></document>""")
    row, = word(buf.getvalue())
    assert row["text"] == "Achievement"
    assert (row["body"],row["row"],row["cell"]) == (1,1,1)


def test_pdf_restriction():
    with pymupdf.open() as doc:
        doc.new_page()
        doc.new_page().insert_text((50,50), "dropout")
        data = doc.tobytes()
    item, = pdf(data, dict(family="parliamentary_reply", sector="education", sha256="test"))
    assert item["page"] == 2 and item["issue"] == "sparse_review"
    assert item["blocks"][0]["text"].strip() == "dropout"


def test_flags():
    assert issue("", True) == "image_review"
    assert issue("", False) == "blank_candidate"
    assert issue("text"*30 + "\ue000"*2, False) == "encoding_review"
    assert issue("6RFLDO "*50, False) == "encoding_review"
    assert not issue("Budget Estimates "*20, False)
