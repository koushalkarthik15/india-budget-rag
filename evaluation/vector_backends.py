"""Compare global ranking, native filters and citations on identical BGE vectors."""
import csv
import io
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from budget_intelligence.answers import REVISION, supported
from budget_intelligence.chroma import ChromaIndex
from budget_intelligence.retrieval import CONTRACT, LexicalIndex, plan, verified_text
from budget_intelligence.semantic import QUERY_PREFIX, SemanticIndex, encode, local_encoder
from .challenge import DIGEST


def compare(corpus, exact, persistent, questions):
    times = {"faiss": [], "chroma": [], "chroma_filtered": []}
    failures = []
    max_error = 0
    scoped_count = 0

    def timed(name, search, *args):
        start = perf_counter()
        scores = search(*args)
        times[name].append((perf_counter() - start) * 1000)
        return scores

    for question in questions:
        scope = plan(question)
        if scope.route != "retrieve":
            continue
        vector = encode(exact.encoder, [QUERY_PREFIX + question])
        reference = timed("faiss", exact.search, vector)
        global_scores = timed("chroma", persistent.search, vector)
        filtered = timed("chroma_filtered", persistent.search, vector, scope)
        expected = {row["canonical_alias"] for row in corpus.candidates(scope)}
        scoped_count += 1
        if set(reference) != set(global_scores) or set(filtered) != expected:
            failures.append([question, "candidate identifiers"])
            continue
        error = max(abs(reference[k] - v) for scores in (global_scores, filtered)
                    for k, v in scores.items())
        max_error = max(max_error, error)
        if error > 1e-5:
            failures.append([question, "cosine similarity"])
        if sorted(reference, key=lambda k: (-reference[k], k))[:3] != sorted(
                global_scores, key=lambda k: (-global_scores[k], k))[:3]:
            failures.append([question, "global top three"])
        baseline = corpus.candidates(scope, reference)
        hits = corpus.candidates(scope, filtered)
        if hits != baseline or (hits and supported(question, hits[0]) != supported(question, baseline[0])):
            failures.append([question, "scoped citation or support"])
    if not scoped_count or persistent.collection.count() != len(corpus.keys):
        raise ValueError("Invalid comparison coverage or collection count")
    return dict(narrative_queries=scoped_count, max_score_difference=max_error,
                median_search_ms={m: round(median(t), 4) for m, t in times.items()},
                failures=failures)


def main():
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    corpus = LexicalIndex.frozen(lock)
    encoder, revision = local_encoder(REVISION)
    exact = SemanticIndex(corpus, encoder)
    persistent = ChromaIndex(corpus, encoder, revision, documents=exact.documents)
    original = verified_text(CONTRACT / "questions.csv", lock["questions_sha256"])
    challenge = verified_text(Path(__file__).with_name("retrieval_challenge.csv"), DIGEST)
    questions = [r["question"] for data in (original, challenge)
                 for r in csv.DictReader(io.StringIO(data))]
    result = compare(corpus, exact, persistent, questions)
    print(json.dumps(dict(result, created=persistent.created, vectors=persistent.collection.count(),
                          collection=persistent.collection.name, model_revision=revision), indent=2))
    if result["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
