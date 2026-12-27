# Indian Budget Evidence for RAG and OKRs

A Python 3.12 pipeline for answering three different questions: what did a
state budget, what did it report doing, and how did an indicator change?
The pipeline keeps those answers separate so a policy promise cannot be
mistaken for spending or a measured outcome.

**Scope:** Andhra Pradesh and Telangana, FY 2021-22 through 2023-24.
Education, health and agriculture. Acquisition is frozen. The evidence layer
is built. The cited-answer prototype supports offline retrieval, structured
lookups and optional Gemini sentence selection.

## Ask a question

Use the project environment with the Windows lock and cached local search
model. BM25 works without the embedding model. A separate search-only
environment also needs requests and python-dotenv for Gemini.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m budget_intelligence.answers "What was Telangana health actual in FY 2023-24?"
& $py -B -m budget_intelligence.answers "What school supplies did AP describe in 2023-24?"
& $py -B -m budget_intelligence.answers --method bm25 "What did Telangana propose for TIMS hospitals in 2022-23?"
```

For Gemini, copy .env.example to .env if missing and set GEMINI_API_KEY
locally. GEMINI_MODEL overrides the default. Only opt in for questions
and excerpts you may send to Google. The command sends the narrative
question, editorial context and passage sentences. SQL, indicators and
rejected requests bypass Gemini. The application resolves citation metadata.

```powershell
& $py -B -m budget_intelligence.answers --gemini "Where did Telangana propose TIMS hospitals in 2022-23?"
```

With gemini_status selected, the model selected complete source sentences.
An empty selection produces an abstention. On a missing key, HTTP failure
or invalid selection, the output includes a status and the full local passage.
This is extractive QA. The vocabulary check can reject valid paraphrases
and cannot establish logical entailment. Review the source before reuse.

Run `& $py -B -m evaluation.challenge` for candidate retrieval and
`& $py -B -m evaluation.answer_evaluation` for offline answer checks.
The separate 24-question set was written after the initial comparison.
Semantic retrieval returned the right first citation on 12/12 supported
requests and returned candidates for 12/12 unsupported requests. The
answer check was developed using those failures. Its 24/24 result is
regression evidence only. Neither command calls Gemini.

## Local retrieval evaluation

After setup, run `& $py -B -m evaluation.retrieval_evaluation` from the
repository root with the frozen local evidence and question set present.
The command verifies input hashes and prints JSON with per-question ranks.
Global ranks measure canonical text matching. Scoped ranks require the
correct citation edition. Metadata-only ranks use stable alias ordering.
The router only classifies financial and indicator questions. No queries
are executed by that benchmark and no generated answers are scored.

### Optional local semantic benchmark

Use a separate Python 3.12 environment from the repository root. The
following setup downloads dependencies and public BGE model files.
Use the review-approved local corpus only. Never add questions to the index.

```powershell
py -3.12 -m venv .venv-search
$search = '.\.venv-search\Scripts\python.exe'
& $search -m pip install torch --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE) { throw 'Torch install failed' }
& $search -m pip install -r requirements-search.txt
if ($LASTEXITCODE) { throw 'Search install failed' }
& $search -m pip check
if ($LASTEXITCODE) { throw 'Dependency check failed' }
& $search tools/download_embedding_model.py
if ($LASTEXITCODE) { throw 'Model download failed' }
```

Run the offline comparison in that environment.

```powershell
& $search -B -m pytest -q tests/test_semantic.py tests/test_retrieval.py -rs -p no:cacheprovider
if ($LASTEXITCODE) { throw 'Search tests failed' }
& $search -B -m evaluation.semantic_evaluation --details
```

The report includes the model commit, installed versions and per-question
ranks. Reuse the reported commit with `--revision` for subsequent runs.
FAISS stores normalized canonical vectors in memory. Global RRF combines
the first five positive results per method with equal weights and k=60.
The same metadata and citation resolver applies to all three methods.
Positive cosine similarity alone cannot establish that a passage supports
a claim. This experiment does not authorize generated answers.

#### Development results

The frozen set contains 24 narrative questions, five required abstentions
and four structured requests. Global search ranks 22 canonical entries.
Scoped search scores the exact citation after predicted filters.

| Method | Global first | Global top three | Global MRR | Scoped first |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 18/24 | 20/24 | 0.8115 | 23/24 |
| BGE with FAISS | 17/24 | 23/24 | 0.8208 | 24/24 |
| Hybrid RRF | 19/24 | 22/24 | 0.8677 | 24/24 |

Only two questions had multiple eligible citations. The AP health
communities passage ranked fifth globally with BGE and eighth with RRF.
Both selected the correct edition after filtering. All five required
abstentions came from routing. These results do not establish performance
on unfamiliar questions or rejection of irrelevant in-scope passages.
Use BGE as the next scoped candidate baseline and keep RRF experimental
until unseen queries show a benefit. Model revision for this run was
`5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`.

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
