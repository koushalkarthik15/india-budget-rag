# Indian Budget Evidence for RAG and OKRs

A Python 3.12 pipeline for answering three different questions: what did a
state budget, what did it report doing, and how did an indicator change?
The pipeline keeps those answers separate so a policy promise cannot be
mistaken for spending or a measured outcome.

**Scope:** Andhra Pradesh and Telangana, FY 2021-22 through 2023-24.
Education, health and agriculture. Acquisition is frozen. The evidence layer
is built; retrieval evaluation and answer generation are not yet implemented.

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
