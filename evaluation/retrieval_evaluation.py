"""Print a read-only JSON evaluation. Gold fields are used only for scoring."""
import csv
import io
import json
from collections import Counter

from budget_intelligence.retrieval import CONTRACT, LexicalIndex, plan, verified_text


def rank(keys, target):
    return keys.index(target) + 1 if target in keys else None


def metrics(ranks):
    return {
        "n": len(ranks),
        "hit_at_1": ranks.count(1),
        "recall_at_3": sum(bool(r and r <= 3) for r in ranks),
        "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 4),
    }


def evaluate(index, questions, scorer=None):
    score = scorer or index.scores
    details = []
    for q in questions:
        text = q["question"]
        scope = plan(text)
        scores = score(text) if scope.route == "retrieve" else {}
        control = index.candidates(scope)
        hits = index.candidates(scope, scores)
        route = "abstain" if scope.route == "retrieve" and not hits else scope.route
        record = dict(question=text, expected_route=q["route"], predicted_route=scope.route,
                      disposition=route, eligible=len(control), hits=[r["alias"] for r in hits])
        if q["route"] == "retrieve":
            target = index.rows[q["alias"]]
            if any(target[k] != q[k] for k in ("state", "sector", "document_fy", "role")):
                raise ValueError("Question citation mismatch")
            if not scores:
                scores = score(text)  # Diagnostic only, independent of routing.
            global_keys = sorted((k for k in scores if scores[k] > 0), key=lambda k: (-scores[k], k))
            record.update(expected_alias=q["alias"],
                          global_rank=rank(global_keys, target["canonical_alias"]),
                          metadata_rank=rank([r["alias"] for r in control], q["alias"]),
                          scoped_rank=rank(record["hits"], q["alias"]))
        details.append(record)
    positives = [r for r in details if r["expected_route"] == "retrieve"]
    return dict(
        questions=len(details),
        correct_routes=sum(r["predicted_route"] == r["expected_route"] for r in details),
        correct_dispositions=sum(r["disposition"] == r["expected_route"] for r in details),
        correct_abstentions=sum(r["disposition"] == r["expected_route"] == "abstain" for r in details),
        candidate_counts=Counter(r["eligible"] for r in positives),
        ranking={key: metrics([r[key] for r in positives])
                 for key in ("global_rank", "metadata_rank", "scoped_rank")},
        details=details,
    )


def main():
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    index = LexicalIndex.frozen(lock)
    data = verified_text(CONTRACT / "questions.csv", lock["questions_sha256"])
    report = evaluate(index, csv.DictReader(io.StringIO(data)))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
