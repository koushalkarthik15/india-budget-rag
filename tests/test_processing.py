import csv
import sqlite3
import json
import pymupdf as fitz
import pytest
from scraper import processing as p


def test_processing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "downloads"
    folder.mkdir()
    manifest = tmp_path / "components.csv"
    rows = []
    for i in range(2):
        path = folder / f"{i}.pdf"
        with fitz.open() as doc:
            page = doc.new_page()
            if i == 0:
                page.insert_textbox((10, 10, 500, 500), "Education allocation. " * 10)
            doc.save(path)
        rows.append(
            dict(
                slot=f"part{i}",
                status="verified",
                scope="state",
                series="accounts",
                fy="2024-25",
                volume="II",
                url="manual:test",
                source="https://example.gov.in",
                path=str(path),
                pages=1,
                sha256=p.checksum(path),
            )
        )
    with manifest.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    assert p.run(manifest, 2, 30) == 0
    assert p.run(manifest, 2, 30) == 0
    db = sqlite3.connect(p.ROOT / "registry.sqlite")
    assert db.execute("select state from attempts order by id").fetchall() == [
        ("native_ready",),
        ("review",),
    ]
    artifact = p.Path(
        db.execute("select artifact from attempts where id=1").fetchone()[0]
    )
    assert json.loads(artifact.read_text())["page"] == 1
    db.execute("update attempts set state='running' where id=1")
    db.commit()
    path.write_bytes(b"changed")
    assert p.run(manifest, 2, 30) == 1
    assert db.execute("select state from attempts order by id").fetchall()[-2:] == [
        ("native_ready",),
        ("failed",),
    ]
    assert db.execute("select state from attempts where id=1").fetchone() == (
        "interrupted",
    )
    db.close()
    with pytest.raises(ValueError):
        p.Component.read(dict(rows[0], status="pending"))
    with pytest.raises(ValueError):
        p.Component.read(dict(rows[0], path="../bad.pdf"))
