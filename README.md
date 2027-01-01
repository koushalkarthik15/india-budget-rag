# Indian Budget Evidence for RAG and OKRs

The [Budget Atlas definition of success](PRODUCT_GOAL.md) describes the
conversation users should be able to complete, from spending trends to a
proposed OKR.

A Python 3.12 pipeline for answering three different questions: what did a
state budget, what did it report doing, and how did an indicator change?
The pipeline keeps those answers separate so a policy promise cannot be
mistaken for spending or a measured outcome.

**Scope:** Andhra Pradesh and Telangana, FY 2021-22 through 2023-24.
Education, health and agriculture. Approved evidence stays frozen while
targeted narrative acquisition runs in separate staging. The evidence layer
is built. The cited-answer prototype supports offline retrieval, structured
lookups, optional Gemini sentence selection and proposed OKRs.

Start with [application modules](budget_intelligence/README.md),
[evaluation methods](evaluation/README.md) or the
[evidence design](#evidence-design).
For setup, see [local development](#local-development).

## Explore Budget Atlas

Start the [local API](#run-the-local-api), then open a second PowerShell
terminal at the project root with Node 22.12+.

```powershell
Set-Location frontend
npm.cmd ci  # first setup only
npm.cmd run dev
```

Open the local URL printed by Vite. Try an example in Ask Atlas and expand
Sources to check the evidence. Recent questions last until reload. OKR
studio drafts proposals for human review. Ask Atlas defaults to local routing.
When the server allows Gemini, check the planning box to share the next
question with Google. It resets after submission, including example clicks.
When the context strip appears, reply with the missing field or change one
detail. Try “How much did Telangana spend on education?”, then “2023-24”,
then “Compare that with Andhra Pradesh”. These turns work offline.
Clear context or start a new question to reset. Clicking a previous result
restores its scope. The browser keeps recent results in memory until reload.
Vite proxies `/api` to localhost port 8000 during development.
For a static build, run `npm.cmd run build` and serve `dist` behind a
server that forwards the same API path.

## Run the local API

Use the existing evidence workspace and Python environment with the
cached BGE model, ChromaDB and application dependencies. Install the API
dependencies once with `& $py -m pip install -r requirements-api.txt`.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m uvicorn budget_intelligence.api:app --host 127.0.0.1 --port 8000
```

Open [Swagger UI](http://127.0.0.1:8000/docs) or use the
[OpenAPI schema](http://127.0.0.1:8000/openapi.json). Use one worker so
the question and planning routes share one lazy Chroma assistant.
Stop the server with Ctrl+C. Keep it on localhost. This local prototype
has no authentication, rate limiting or public hosting configuration.

| Method and route | Behavior |
| --- | --- |
| GET /api/health | Check local evidence inventory and report whether search is loaded. No model warmup or provider probe. |
| GET /api/coverage | Report fiscal coverage, evidence roles and separate indicator periods. |
| GET /api/finance | Filter by state, sector, fy and stage. Returns nominal amounts with workbook cells. |
| GET /api/outcomes | Filter by state, sector, period_type and period. A period requires its type. |
| GET /api/comparison | Supply state, sector, fy, stage and change one of compare_state, compare_fy or compare_stage. |
| POST /api/query | Send a single question. Unsupported requests return an abstention with empty citations. |
| POST /api/okrs | Supply state, sector and target_period. Optional baseline_period, improvement, focus and contextual follow the CLI. |

In a second PowerShell window:

```powershell
$api = 'http://127.0.0.1:8000/api'
Invoke-RestMethod "$api/health"
Invoke-RestMethod "$api/comparison?state=TS&sector=health&fy=2023-24&stage=BE&compare_stage=actual"
$question = @{question='What school supplies did AP describe in 2023-24?'}
Invoke-RestMethod "$api/query" -Method Post -ContentType application/json -Body ($question | ConvertTo-Json)
$okr = @{state='AP'; sector='education'; target_period='2027-28'; improvement=10; contextual=$true}
Invoke-RestMethod "$api/okrs" -Method Post -ContentType application/json -Body ($okr | ConvertTo-Json)
```

Use the short sector names education, agriculture and health as filters.
Finance returns the broader RBI group identifier. INR is an integer.
Crore, decimal percentages and indicator values are strings to preserve
precision. A zero comparison base yields a null percentage.

Both POST routes default to local processing. To enable Gemini, configure
the key in the server's local .env and set `$env:BUDGET_ALLOW_GEMINI = '1'`
before starting Uvicorn. Send `"gemini": true` only on requests you want
to share as described below. Never send provider keys in request bodies.
The API returns 403 for disabled Gemini requests, 422 for invalid inputs,
404 for absent observations and 503 for unavailable evidence. The first
narrative request may take longer while the cached model loads.

For local debugging, set `$env:BUDGET_LOG_LEVEL = 'INFO'` before starting
the server or CLI. Use `DEBUG` to include source aliases. Match the
`X-Request-ID` response header to the JSON events on stderr. See the
[tracing guide](budget_intelligence/README.md#tracing-a-question).

## Generate a proposed OKR

In Ask Atlas, try “What was Telangana rice yield in crop year 2022-23?”
and choose **Plan an OKR**. An indicator answer carries its verified
reporting period into the baseline selector. Financial and narrative
answers carry state and sector only. The studio initially selects the
latest indicator in that case. Interstate comparisons offer both states
separately. The budget overview and comparison views also open the studio.

Review actual spending and outcomes on their own reporting calendars.
Expand any period for citations. Policy background uses a matching
topic passage from the newest matching edition, falling back to related
sector context. Older passages are labelled historical and kept separate
from latest-year evidence. This can differ from the original answer.
Missing background does not establish that a policy
was absent. Choose a future period and planning focus. Leaving the
relative improvement blank keeps the numeric target open. Every draft
is a proposal requiring review. Changing inputs clears the draft.

The preview uses `GET /api/planning-evidence?state=TS&sector=agriculture`
locally. Drafting uses `POST /api/okrs` with contextual evidence. The
optional Gemini drafting checkbox applies to one proposal only and is
independent of Ask Atlas permissions. No original question or chat history
is sent for drafting.

Use AP or TS, one supported sector and a proposed reporting period later
than the available observations. Health uses calendar years, education
school years and agriculture crop years. The latest verified observation
is the default baseline. Override it with `--baseline-period`.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m budget_intelligence.okrs AP health 2028
& $py -B -m budget_intelligence.okrs AP education 2027-28 --improvement 10 --focus outreach
& $py -B -m budget_intelligence.okrs TS agriculture 2027-28 --focus access --gemini
```

Each result is a proposal for human review. The historical baseline
includes its original and cross-check citations. Verify current conditions
before adopting a proposal. No budget figure is used to infer achievement.

```mermaid
flowchart TD
    I[State, sector and proposed period] --> B{Matching baseline and valid period?}
    B -->|No| X[Reject request]
    B -->|Yes| S{User supplied improvement?}
    S -->|No| D[Directional result with numeric target pending]
    S -->|Yes| T[Validate percentage and compute proposed target]
    T -->|Invalid| X
    T -->|Valid| A{Gemini enabled?}
    D --> A
    A -->|No| F[Use focus-based action]
    A -->|Yes| G{Valid action selection?}
    G -->|No| F
    G -->|Yes| P[Proposal with owner, measurement and cited baseline]
    F --> P
```

[scenario](budget_intelligence/okrs.py) applies a relative improvement
above zero and up to 100%, rounding the result to two decimal places.
A 10% relative reduction from a 12.5% dropout baseline proposes 11.25%.
It is a planning scenario only. Without a percentage the target stays null.
[action](budget_intelligence/okrs.py) supports measurement, outreach and
access. With `--gemini`, only the generic objective, focus and suggested
actions go to Google. Python validates the selected index and retains
control of the objective, key result, proposed owner and citations.

### Draft an OKR with spending, indicator and policy context

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m budget_intelligence.okrs AP health 2028 --focus access --contextual
& $py -B -m budget_intelligence.okrs AP health 2028 --focus access --contextual --gemini
```

The first command assembles evidence locally and uses a template. The
second sends Gemini the generic objective stem, planning focus, indicator
name, direction, period type, qualitative movements and the approved
passage text if available. It keeps the structured amounts, indicator
values, citations, owner and proposed target local. Using both flags
opts in to this additional disclosure. Without --contextual the original
action selection mode remains available.

[context](budget_intelligence/planning.py) uses the full historical window
even when a different baseline is requested. Nominal actual expenditure
and outcome indicators have separate period labels. Movement means up,
flat or down from the preceding observation in the same series. These
comparisons cannot establish programme impact. Only the latest approved
document FY is searched. TOPICS limits the sector background. Listings,
audit caveats and unrelated guidance are excluded. A missing passage
leaves structured context available. Corrupt or unavailable sources stop
assembly instead of silently changing retrieval methods.

```mermaid
flowchart TD
    A[Validate scope and baseline] --> B[Compute key result locally]
    B --> C[Collect cited actuals and indicator series]
    C --> D{Eligible Chroma passage?}
    D -->|Yes| E[Add sector background]
    D -->|No| F[Record evidence gap]
    E --> G{Gemini requested?}
    F --> G
    G -->|No| H[Template proposal]
    G -->|Yes| I{Valid draft returned?}
    I -->|No| H
    I -->|Yes| J[Draft objective and two actions]
    H --> K[Human review with local evidence and key result]
    J --> K
```

The model can supply only the objective and two proposed actions.
Formatting and vocabulary checks reject malformed outputs and common
unsupported claims. They cannot prove factual correctness or feasibility.
Human review is required. Citations support the historical evidence,
not the effectiveness of a suggested action.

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

## Compare persistent ChromaDB with FAISS

ChromaDB is the default for narrative queries. Use `--method semantic`
for the exact FAISS baseline or `--method bm25` for lexical retrieval.
Use the environment containing BGE and FAISS, then run the comparison
twice to check that a new process reopens the same collection.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install 'chromadb>=1.3,<2'
& $py -m pip check
& $py -B -m evaluation.vector_backends
& $py -B -m evaluation.vector_backends
& $py -B -m evaluation.answer_evaluation --method chroma
& $py -B -m budget_intelligence.answers --method chroma "What school supplies did AP describe in 2023-24?"
```

The first Chroma query creates a local collection under
`data/vector_store/chroma` using the approved canonical texts. The collection
name depends on the model revision, texts, IDs and metadata. Later queries
reuse the stored vectors and still encode each incoming question locally.
Questions never enter the collection. Treat the folder as local evidence.
Metadata or content mismatch stops the request. No automatic repair occurs.

```mermaid
flowchart TD
    Q[Question] --> R{Route}
    R -->|Financial or indicator| S[Structured lookup]
    R -->|Unsupported| A[Abstain]
    R -->|Narrative| B{Backend}
    B -->|Chroma| C[Filter by state, sector, evidence kind and FY]
    B -->|FAISS or BM25| D[Rank canonical passages]
    C --> E[Resolve exact edition and role]
    D --> E
    E --> F{Top passage supports the request?}
    F -->|No| A
    F -->|Yes| G[Cited excerpt or optional Gemini selection]
```

In [scope_filter](budget_intelligence/chroma.py), each applicable FY has a
boolean field. AP education shares a vector across two editions. The
[citation resolver](budget_intelligence/retrieval.py) selects physical page
37 for 2022-23 or 40 for 2023-24. Keep scope changes consistent with
`eligible` and the support checks in [answers](budget_intelligence/answers.py).

The comparison shares document and query vectors across both backends.
It checks global top three, cosine scores within 0.00001, scoped IDs,
citation order and support decisions. Timings exclude embedding and setup.
Agreement establishes backend consistency only.

With ChromaDB 1.5.9 both processes agreed with FAISS on all 48 narrative
queries. The second process reused the same 22-vector collection. Its
median search times were 0.16 ms for FAISS, 5.10 ms for Chroma and
5.78 ms for filtered Chroma. These local measurements exclude encoding.
Chroma passed 33 development and 24 challenge answer checks offline.
Chroma provides persistent storage while FAISS remains a faster comparison.

## Stage additional narrative sources

From the repository root, preview the six official survey and outlook
URLs, then download into the ignored review directory. No API key is needed.

```powershell
& .\.venv\Scripts\python.exe -B -m acquisition.narrative_sources
& .\.venv\Scripts\python.exe -B -m acquisition.narrative_sources --download
```

The [source collector](acquisition/narrative_sources.py) uses the
[Telangana publications index](https://des.telangana.gov.in/publications/)
and [AP Finance survey index](https://apfinance.gov.in/socio.html).
Rerun the download command to retry failed transfers. Successful PDF
downloads are cached by SHA-256. Exit 1 indicates an incomplete run.
For hash mismatches, investigate the staged file before retrying.

Review `data/acquisition/narrative-review/candidates.jsonl` alongside
the PDFs and source metadata. This machine-generated queue is replaced
on rerun. Store reviewer decisions separately. English native-text matches
are page leads only. Check the cover, physical and printed pages, relevant
population, claim period and wording before approving any passage.
The [page checks](acquisition/text_quality.py) flag missing Unicode mappings,
control characters, private-use text, CID placeholders, common mojibake,
repeated glyphs, fragmented words, sparse pages and possible scans or blanks.
Inspect `extraction-review.jsonl` in the staging directory even if no keywords
matched. Sparse native text can still produce flagged leads. Unreadable text
is withheld by default. Thresholds are heuristics and can miss plausible
but incorrect text, mixed reading order and missing columns.

To rebuild offline, run the first command below. The second is a slower
alternative with local English OCR for flagged nonblank pages. Both
replace generated queues. OCR output remains a locator for visual review,
never a citation. No trained data is downloaded.

```powershell
& .\.venv\Scripts\python.exe -B -m acquisition.narrative_sources --cached-only
& .\.venv\Scripts\python.exe -B -m acquisition.narrative_sources --cached-only --tessdata .\data\phase4\tessdata
```

A publication dated 2024 may describe FY 2023-24. Never infer the claim
period from the filename. Exclude out-of-scope claims and monetary tables.
The staging queue is never loaded by the application.

## Optional reviewed publication corpus

The default remains 24 passages and 22 search entries. The opt-in snapshot
adds 16 description-only citations from five editions and 15 search entries.
Two surveys share a crop insurance excerpt. Search includes reviewed headings,
while quotes come from the excerpt alone. The source ledger, local PDFs and
generated snapshot are local prerequisites and are excluded from Git.

From the repository root, with the cached sources and embedding model available,
build once and enable the snapshot for a new API process.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m scraper.publication_corpus
if ($LASTEXITCODE) { throw 'Publication build failed' }
& $py -B -m budget_intelligence.answers --expanded "What did the Telangana 2023 Outlook say about KCR Kit?"
$env:BUDGET_PUBLICATIONS = '1'
& $py -B -m uvicorn budget_intelligence.api:app --host 127.0.0.1 --port 8000
```

Set the variable to `0` and restart to revert. Check `publications_enabled`
at `/api/health`. The snapshot digest is pinned in
[editions.py](budget_intelligence/editions.py). Review changes to the
[allowlist](scraper/publication_corpus.py) and rerun the
[comparison](evaluation/README.md) before adopting another digest.

Ask for Telangana Outlook 2022 or 2023, or AP Survey 2021-22 through 2023-24.
The edition must sit beside the title. A year identifying a source establishes
no activity period. These descriptions are excluded from fiscal answers and
the FY coverage grid. Telangana planning may use a topical Outlook excerpt
after exhausting direct budget matches, before using related background.
Proposals retain independently validated baselines and require human review.
The 2024 Outlook, a numerical target and a disputed column boundary remain
outside this release.

## Optional Gemini query planning

Set GEMINI_API_KEY in the local .env. Named Outlook and Survey questions
use local routing. For other questions planning sends the entire question
to Google before routing, including unsupported and financial requests.
Only use it with questions suitable for sharing. The API requires the
server permission above and an explicit `gemini_planner` flag on each request.
CLI opt-in is independent of the API server.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m budget_intelligence.answers --gemini-planner "How much did Telangana actually spend on healthcare in FY23-24?"
$body = @{question='Compare AP and Telangana health spending in 2023-24.'; gemini_planner=$true}
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/query -ContentType application/json -Body ($body | ConvertTo-Json)
```

The response includes `planning.status`, `planning.fallback_used` and the
validated plan if available. Clarifications list missing fields. For
stateless conversation, include `"follow_up": null` on the first query,
then pass the returned `follow_up` object on the next turn. Omitting the
field preserves single-turn routing. If no scope is returned, submit a
complete question. Recognized short replies are resolved locally even
when planning is enabled. No prior messages are sent to the model.
Comparison lines show two observations and the percentage change relative
to the first when defined. Missing credentials, network failures and HTTP
errors use the offline router. HTTP 429 gets one retry after three seconds
before fallback. Invalid plans abstain. The separate
`gemini` option below enables an additional narrative selection call.

## Optional narrative verification

Ask Atlas has a second one-question opt-in. It shares the question and up
to three eligible passages with their editorial context and roles with
Google Gemini. This works independently of planner consent. Use only with
material suitable for external processing. Both controls default to off.
The API requires server permission and `verify_evidence: true` on the
query. Do not combine it with the older `gemini` sentence selector.

```powershell
& .\.venv\Scripts\python.exe -B -m budget_intelligence.answers --verify-evidence "What was the purpose of e-Crop booking in AP agriculture in 2023-24?"
```

The model selects a source and sentence indices. Python returns the
original extract and citation. An explicit unsupported decision abstains.
On verifier failure, the first locally supported passage among the top
three eligible candidates can be shown.
If planning fails over to the offline router, processing stays local.

## Optional Gemini selection

For Gemini, copy .env.example to .env if missing and set GEMINI_API_KEY
locally. GEMINI_MODEL overrides the default. Only opt in for questions
and excerpts you may send to Google. The command sends the narrative
question, editorial context and passage sentences. SQL, indicators and
rejected requests bypass sentence selection. The application resolves citation metadata.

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

The API and CLI read validated products from the offline pipeline.
Financial queries require the exact state, group, fiscal year and stage.
Narrative search ranks canonical passages, then resolves the requested
edition, role and source page. A listing establishes presence only.
Insufficient support leads to abstention. Evaluation questions never
enter the index. Historical trends alone cannot establish causation.

## Local development

Windows PowerShell, from the repository root:

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-win-py312.lock
& $py -m pip install -r requirements-api.txt
& $py -m pip install --no-deps -e .
& $py -m pip check
& $py -B -m pytest -q tests -p no:cacheprovider
```

A clone contains code, tests and configuration. Running the application
against the original evidence requires separately provisioned local data,
source registries, review labels, freeze manifests and model caches.
Use the [evaluation guide](evaluation/README.md) to choose the appropriate
checks. Do not run acquisition or overwrite frozen outputs to replace a
missing input.

## Navigate

- [Acquisition](acquisition/) and [source configurations](configs/)
- [Processing](scraper/) and [tests](tests/)
