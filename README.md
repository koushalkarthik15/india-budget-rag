# Indian Budget Evidence for RAG and OKRs

A Python 3.12 pipeline for answering three different questions: what did a
state budget, what did it report doing, and how did an indicator change?
The pipeline keeps those answers separate so a policy promise cannot be
mistaken for spending or a measured outcome.

**Scope:** Andhra Pradesh and Telangana, FY 2021-22 through 2023-24.
Education, health and agriculture. Acquisition is frozen. The evidence layer
is built. An offline BM25 development benchmark is available. Answer
generation remains pending.

## Local retrieval evaluation

After setup, run `& $py -B -m evaluation.retrieval_evaluation` from the
repository root with the frozen local evidence and question set present.
The command verifies input hashes and prints JSON with per-question ranks.
Global ranks measure canonical text matching. Scoped ranks require the
correct citation edition. Metadata-only ranks use stable alias ordering.
The router only classifies financial and indicator questions. No queries
are executed by that benchmark and no generated answers are scored.

## Structured queries

With the local frozen workspace available, run these from the project root.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m budget_intelligence.analytics "What was Telangana health actual in FY 2023-24?"
& $py -B -m budget_intelligence.analytics "What was AP secondary dropout in school year 2023-24?"
& $py -B -m budget_intelligence.analytics --compare TS 2023-24 health BE --compare TS 2023-24 health actual
& $py -B -m evaluation.structured_evaluation
```

Each comparison uses two groups of state (AP or TS), FY, sector
(education, agriculture or health) and stage (BE, RE or actual).
Change one dimension at a time. Put BE or the earlier FY first.
Changes are second minus first in nominal INR. Percentages use the first
amount as denominator and return null for a zero base. Execution means
actual divided by BE as a percentage. It cannot establish achievement.

Use explicit calendar year for IMR, school year for secondary dropout
and crop year for rice yield. The English question parser accepts a
limited set of exact forms. Unsupported questions return an error.

## Evidence design

| Question | Evidence | Constraint |
| --- | --- | --- |
| How much was budgeted or spent? | [54 validated RBI facts](scraper/finance.py) in SQLite | Keep budget estimates, revised estimates and actuals distinct. |
| What changed? | [18 descriptive observations](scraper/outcomes.py) | Preserve calendar, school and crop periods. No causal inference. |
| What did the document say? | [24 citations, 22 unique retrieval entries](scraper/corpus.py) | Resolve the correct state, sector, year and page. Listings prove presence only. |

[OCR experiments](scraper/recovery.py) exposed unreliable financial cells.
The pipeline uses structured workbooks for amounts and PDFs for narrative
evidence instead. Proposed OKRs are not official targets or verified achievements.

## Local development

Windows PowerShell, from the repository root:

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-win-py312.lock
& $py -m pip install --no-deps -e .
& $py -m pip check
& $py -B -m pytest -q tests -p no:cacheprovider
```

A clone contains code, tests and configuration. The development workspace
(`docs/` and `stages/`), evidence and tokenizer cache are local only.
Full pipeline runs and [workspace checks](_shared/quality-gates.md) require
those files, including source registries, review labels and freeze manifests.
Do not run acquisition or overwrite frozen outputs to satisfy a missing input.

## Navigate

- [Acquisition](acquisition/) and [source configurations](configs/)
- [Processing](scraper/) and [tests](tests/)
