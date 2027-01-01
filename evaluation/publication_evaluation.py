"""Offline regression and edition-specific diagnostic cases, never indexed."""
import argparse
import csv
import io
import json
from pathlib import Path

from budget_intelligence.answers import Assistant, METHODS
from budget_intelligence.retrieval import CONTRACT, verified_text
from .answer_evaluation import check
from .challenge import DIGEST

CASES = {
    "What did the Telangana 2022 Outlook say about crop productivity?": "ts-outlook-2022-p61",
    "What did the Telangana 2022 Outlook say about LaQshya?": "ts-outlook-2022-p133",
    "What did the AP 2021-22 Survey say about ICDS?": "ap-survey-2021-22-p247",
    "What did the AP 2022-23 Survey say about school dropout monitoring?": "ap-survey-2022-23-p342",
    "What did the AP 2022-23 Survey say about vocational education and dropout?": "ap-survey-2022-23-p220",
    "What did the AP 2022-23 Survey say about child death review?": "ap-survey-2022-23-p239",
    "What did the AP 2023-24 Survey say about micro irrigation?": "ap-survey-2023-24-p83",
    "What did the AP 2023-24 Survey say about midwifery?": "ap-survey-2023-24-p235",
    "What did the Telangana 2023 Outlook say about KCR Kit?": "ts-outlook-2023-p167",
    "What scholarships did the Telangana 2022 Outlook describe?": "ts-outlook-2022-p177",
    "What scholarships did the Telangana 2023 Outlook describe?": "ts-outlook-2023-p165",
    "What did the Telangana 2022 Outlook say about farm mechanisation?": "ts-outlook-2022-p63",
    "What did the Telangana 2023 Outlook say about Amma Vodi transport?": "ts-outlook-2023-p137",
    "What did the AP 2021-22 Survey say about crop insurance?": "ap-survey-2021-22-p58",
    "What did the AP 2022-23 Survey say about crop insurance?": "ap-survey-2022-23-p58",
    "What did the AP 2023-24 Survey say about vocational education?": "ap-survey-2023-24-p217",
    "What did the Telangana 2024 Outlook say about KCR Kit?": "",
    "What did the Telangana 2023-24 Outlook say about KCR Kit?": "",
    "What did the Telangana 2023 Outlook say about KCR Kit in 2022-23?": "",
    "What did the AP 2023 Survey say about crop insurance?": "",
    "How much did Telangana spend on KCR Kit according to the 2023 Outlook?": "",
    "What did the Telangana 2023 Outlook say about newborn vaccines?": "",
    "What did the Telangana Outlook say about KCR Kit in 2023?": "",
    "Did Telangana actually deliver KCR Kit according to the 2023 Outlook?": "",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", choices=METHODS, default="chroma")
    args = parser.parse_args()
    lock = json.loads((CONTRACT / "freeze.json").read_text(encoding="utf-8"))
    suites = {
        "development": verified_text(CONTRACT / "questions.csv", lock["questions_sha256"]),
        "challenge": verified_text(Path(__file__).with_name("retrieval_challenge.csv"), DIGEST),
    }
    failed = False
    for expanded in (False, True):
        assistant = Assistant(args.method, expanded=expanded)
        report = {name: check(assistant, csv.DictReader(io.StringIO(data)))
                  for name, data in suites.items()}
        report["editions"] = check(assistant, [
            dict(question=q, alias=a if expanded else "") for q, a in CASES.items()])
        print(json.dumps(dict(expanded=expanded, results=report)), flush=True)
        failed |= any(r["failures"] for r in report.values())
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
