import io
import zipfile
import zlib
from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from acquisition import readiness as audit


def test_workbook_not_recalculated():
    book = Workbook()
    book.active.title = "Annual Targets"
    book.active["A1"] = "=1+1"
    book.create_sheet("Supporting").sheet_state = "hidden"
    stream = io.BytesIO()
    book.save(stream)
    result = audit.inspect(stream.getvalue(), ".xlsx")
    assert result["hidden"] == result["formulas"] == result["uncached"] == 1
    assert "target" in audit.signals(result["sample"])


def test_lock_requires_name_and_size():
    assert audit.lock_file(dict(member="a.rar!/dir/~$file.doc", size=162))
    assert not audit.lock_file(dict(member="a.rar!/dir/file.doc", size=162))
    assert not audit.lock_file(dict(member="~$file.doc", size=4096))


def test_rar_bad_crc(monkeypatch, tmp_path):
    item = SimpleNamespace(filename="a.doc", file_size=3, CRC=zlib.crc32(b"abc"),
                           is_dir=lambda: False, is_file=lambda: True, file_redir=None)
    from contextlib import nullcontext
    archive = SimpleNamespace(infolist=lambda: [item], needs_password=lambda: False)
    monkeypatch.setattr(audit, "DIR", tmp_path)
    monkeypatch.setattr(audit.rarfile, "RarFile", lambda *a, **kw: nullcontext(archive))
    monkeypatch.setattr(audit.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=b"xyz"))
    with pytest.raises(ValueError, match="a.doc"):
        list(audit.rar_members(b"test"))


def test_member_changed(tmp_path):
    path = tmp_path / "sample.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a.doc", b"changed")
    with pytest.raises(ValueError, match="Member mismatch"):
        audit.load_member(path, "a.doc", "", audit.sha(b"original"))
