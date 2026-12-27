"""Offline comparison with a shared question set, candidate policy and citation resolver."""
import argparse
import csv
import io
import json
from importlib.metadata import version
from time import perf_counter

from budget_intelligence.retrieval import CONTRACT, LexicalIndex, verified_text
from budget_intelligence.semantic import MODEL, SemanticIndex, fuse, local_encoder
from evaluation.retrieval_evaluation import evaluate


def compare(index, dense, questions):
    # Cache scores for this run only. A question is never added to either index.
    lexical, semantic, hybrid = {}, {}, {}
    latencies = {"bm25": [], "semantic": [], "hybrid": []}
    for q in questions:
        text = q["question"]
        start = perf_counter()
        lexical[text] = index.scores(text)
        mid = perf_counter()
        semantic[text] = dense.scores(text)
        end = perf_counter()
        hybrid[text] = fuse(lexical[text], semantic[text])
        latencies["hybrid"].append(perf_counter() - start)
        latencies["bm25"].append(mid - start)
        latencies["semantic"].append(end - mid)

    reports = {}
    for method, scores in (("bm25", lexical), ("semantic", semantic), ("hybrid", hybrid)):
        report = evaluate(index, questions, scores.__getitem__)
        times = sorted(latencies[method])
        report["scoring_p95_ms"] = round(times[(95 * len(times) - 1) // 100] * 1000, 3)
        reports[method] = report
    return reports


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", help="Previously cached model commit")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    corpus = LexicalIndex.frozen(lock)
    if len(corpus.keys) != 22 or len(corpus.rows) != 24:
        raise ValueError("Unapproved corpus size")
    encoder, revision = local_encoder(args.revision)
    dense = SemanticIndex(corpus, encoder)
    data = verified_text(CONTRACT / "questions.csv", lock["questions_sha256"])
    questions = list(csv.DictReader(io.StringIO(data)))
    reports = compare(corpus, dense, questions)
    if dense.index.ntotal != len(corpus.keys):
        raise ValueError("Index size changed during evaluation")
    for report in reports.values():
        report["scoped_misses"] = [r["expected_alias"] for r in report["details"]
                                   if r.get("expected_alias") and r["scoped_rank"] != 1]
        if not args.details:
            del report["details"]
    packages = ("faiss-cpu", "sentence-transformers", "torch", "transformers", "numpy", "rank-bm25")
    print(json.dumps(dict(model=MODEL, revision=revision, vectors=dense.index.ntotal,
                          dimension=dense.index.d, corpus=lock["retrieval_sha256"],
                          packages={p: version(p) for p in packages}, reports=reports), indent=2))


if __name__ == "__main__":
    main()
