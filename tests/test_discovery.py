import pytest

from budget_intelligence import editions
from budget_intelligence.answers import Assistant
from budget_intelligence.conversation import FollowUp, resolve


@pytest.fixture(scope="module")
def assistant():
    if not editions.snapshot_path(editions.SNAPSHOT).exists():
        pytest.skip("Requires the reviewed local snapshot")
    return Assistant("bm25", expanded=True)


@pytest.mark.parametrize("question,aliases", [
    ("What initiatives has Telangana described for reducing infant mortality?", {"ts-outlook-2023-p167"}),
    ("How is Telangana addressing school dropouts?", {"ts-outlook-2022-p177", "ts-outlook-2023-p165"}),
    ("What programmes support crop insurance in Andhra Pradesh?",
     {"ap-survey-2021-22-p58", "ap-survey-2022-23-p58"}),
    ("What initiatives does AP describe for micro irrigation?", {"ap-survey-2023-24-p83"}),
])
def test_discovery(assistant, question, aliases):
    result = assistant.planned_answer(question)
    citation, = result["citations"]
    assert citation["alias"] in aliases and citation["claim_period"] is None
    assert result["answer"] == assistant.index.rows[citation["alias"]]["text"]


@pytest.mark.parametrize("question", [
    "Did Telangana initiatives reduce infant mortality?",
    "What initiatives actually reduced infant mortality in Telangana?",
    "What initiatives address infant mortality in Hyderabad, Telangana?",
    "What initiatives address infant mortality in Telangana in 2023?",
    "What initiatives address infant mortality in AP and Telangana?",
    "How much did Telangana spend on infant mortality initiatives?",
    "What initiatives address newborn vaccines in Telangana?",
])
def test_discovery_boundaries(assistant, question):
    result = assistant.answer(question)
    assert result["route"] == "abstain" and not result["citations"]


def test_follow_up_preserves_topic_not_year(assistant):
    first = assistant.answer("What was the infant mortality rate in Telangana in 2021?")
    previous = FollowUp(**first["follow_up"])
    result = resolve("What initiatives has the government introduced to address this?", previous, assistant)
    citation, = result["citations"]
    assert citation["edition"] == "2023" and citation["physical_page"] == 167
    assert citation["claim_period"] is None
