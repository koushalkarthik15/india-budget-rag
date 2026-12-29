"""Keep evaluator tests independent of current application pass rates."""
from collections import Counter

import pytest

from budget_intelligence.answers import Assistant
from evaluation.language_evaluation import cases, grade, references


@pytest.fixture(scope="module")
def refs():
    return references()


def test_inventory_and_reference_keys(refs):
    assert Counter(row["intent"] for row in cases()) == dict(
        sql=12, indicator=6, retrieve=4, compare=4, clarify=6, abstain=8)
    for row in cases():
        intent, target = row["intent"], row["target"]
        if intent == "retrieve":
            assert target in refs["retrieve"]
        elif intent in ("sql", "indicator", "compare"):
            keys = target.split(";")
            assert len(set(keys)) == len(keys) == (2 if intent == "compare" else 1)
            for key in keys:
                assert tuple(key.split()) in refs["sql" if intent == "compare" else intent]


@pytest.mark.parametrize("intent", ["sql", "indicator", "retrieve"])
def test_citation_and_content_required(intent, refs):
    case = next(c for c in cases() if c["intent"] == intent)
    result = Assistant("bm25").answer(case["question"])
    assert grade(case, result, refs) is None
    assert grade(case, dict(result, citations=result["citations"][1:]), refs) == "citations"
    assert grade(case, dict(result, answer="unverified"), refs)
    if intent == "sql":
        value = refs["sql"][tuple(case["target"].split())]["crore"]
        wrong = result["answer"].replace(value, "1" + value)
        assert grade(case, dict(result, answer=wrong), refs) == "value or unit"


def test_comparison_pairs_values_with_states(refs):
    case = next(c for c in cases() if c["intent"] == "compare")
    a, b = [refs["sql"][tuple(key.split())] for key in case["target"].split(";")]
    result = dict(route="compare", citations=a["citations"] + b["citations"])
    for first, second, expected in [(a, b, None), (b, a, "value or unit")]:
        result["answer"] = (f"TS 2023-24 health actual {first['crore']} crore\n"
                            f"AP 2023-24 health actual {second['crore']} crore")
        assert grade(case, result, refs) == expected


def test_clarification_is_distinct_from_refusal():
    case = dict(intent="clarify", target="state")
    result = dict(route="abstain", answer="Unsupported", citations=[])
    assert grade(case, result, {}) == "route"
    assert grade(dict(intent="abstain", target="district"), result, {}) is None
    result.update(route="clarify", answer="Which state?", missing_fields=["year"])
    assert grade(case, result, {}) == "missing field"
    result["missing_fields"] = ["state"]
    assert grade(case, result, {}) is None
    result["citations"] = [{}]
    assert grade(case, result, {}) == "unexpected citations"
