"""Score first citation and unsupported candidate returns on a separate challenge."""
import csv
import io
import json
from pathlib import Path

from budget_intelligence.answers import REVISION
from budget_intelligence.retrieval import CONTRACT, LexicalIndex, plan, verified_text
from budget_intelligence.semantic import SemanticIndex, fuse, local_encoder

DIGEST = "8a7c313367710ed57634764f3ae3931ca8ee32f6954de51275c10dde0161c678"


def evaluate(index, dense, rows):
    details = []
    for row in rows:
        question = row["question"]
        scope = plan(question)
        lexical = index.scores(question)
        semantic = dense.scores(question)
        record = dict(row)
        for method, scores in (("bm25", lexical), ("semantic", semantic),
                               ("hybrid", fuse(lexical, semantic))):
            hits = index.candidates(scope, scores)
            record[method] = hits[0]["alias"] if hits else ""
        details.append(record)
    positive = [d for d in details if d["alias"]]
    negative = [d for d in details if not d["alias"]]
    summary = {m: dict(correct_first=sum(d[m] == d["alias"] for d in positive),
                       unsupported_candidates=sum(bool(d[m]) for d in negative))
               for m in ("bm25", "semantic", "hybrid")}
    return dict(positive=len(positive), negative=len(negative), summary=summary, details=details)


def main():
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    index = LexicalIndex.frozen(lock)
    encoder, revision = local_encoder(REVISION)
    dense = SemanticIndex(index, encoder)
    data = verified_text(Path(__file__).with_name("retrieval_challenge.csv"), DIGEST)
    report = evaluate(index, dense, csv.DictReader(io.StringIO(data)))
    if dense.index.ntotal != len(index.keys):
        raise ValueError("Index size changed")
    print(json.dumps(dict(report, revision=revision, challenge_sha256=DIGEST), indent=2))


if __name__ == "__main__":
    main()
