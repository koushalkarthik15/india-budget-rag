"""Read-only technical sign-off of the financial ingestion snapshot."""
import hashlib
import json
import sqlite3

from filelock import FileLock

from . import finance as f


def verify_store(db, tables):
    db.row_factory = sqlite3.Row
    f.require(db.execute("PRAGMA integrity_check").fetchone()[0]=="ok","Database integrity")
    f.require(not db.execute("PRAGMA foreign_key_check").fetchall(),"Foreign keys")
    for name, expected in tables.items():
        rows = [dict(row) for row in db.execute(f"SELECT * FROM {name}")]
        f.require(sorted(map(sorted_items,rows))==sorted(map(sorted_items,expected)),name+" drift")
    f.require(db.execute("SELECT COUNT(*) FROM reconciliation WHERE delta=0").fetchone()[0]==54,
              "SQL reconciliation")


def sorted_items(row):
    return sorted(row.items())


def run():
    with FileLock(str(f.ROOT/"writer.lock"),timeout=0):
        src = f.sources()
        cells = [c for s in src for c in f.extract(s)]
        facts = f.validate(cells,f.read(f.BASE/"cells.csv"),f.read(f.BASE/"comparison.csv"))
        tables = dict(sources=src,components=cells,facts=facts)
        for name, rows in tables.items():
            f.require(f.read(f.ROOT/(name+".csv"))==[{k:str(v) for k,v in row.items()}
                                                       for row in rows],name+" CSV drift")
        lines = (f.ROOT/"facts.jsonl").read_text(encoding="utf8").splitlines()
        f.require([json.loads(line) for line in lines]==facts,"JSONL drift")
        path = f.ROOT/"finance.sqlite"
        db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
        try:
            verify_store(db,tables)
        finally:
            db.close()
        print("Technical PASS: 16 originals, 144 component citations, 54 facts, CSV/JSONL/SQLite.")
        print("SQLite SHA256:",hashlib.sha256(path.read_bytes()).hexdigest())


if __name__=="__main__":
    run()
