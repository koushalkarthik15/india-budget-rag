# Evaluation guide

Use the [definition of success](../PRODUCT_GOAL.md) for end-to-end review.
The runners below assess individual parts of that conversation.

Choose a runner by the behavior under investigation. Run from the
repository root with the [local prerequisites](../README.md) available.
Each module prints a JSON report. Read the individual failures before
accepting a change.

### Publication comparison

Run `python -B -m evaluation.publication_evaluation --method bm25` and
repeat with `--method chroma` after building the local snapshot. Both must
retain 33/33 development and 24/24 challenge results. The frozen control
must abstain on all 24 publication requests. The expanded index must
resolve all 16 named excerpts to the right page and source hash, and
abstain on all eight unsupported requests. The runner fails on any mismatch.
These cases were written against reviewed passages and used during development.
They measure routing and citation selection, not generalization to unseen
paraphrases, generated prose quality or verified programme results.

| Question | Runner | Check |
| --- | --- | --- |
| Did structured lookups change? | [structured_evaluation](structured_evaluation.py) | Compare SQL and indicator results with exports and structured questions. |
| Did routing or BM25 change? | [retrieval_evaluation](retrieval_evaluation.py) | Separate global ranks, metadata order and exact citation ranks. |
| Does semantic search or fusion help? | [semantic_evaluation](semantic_evaluation.py) | Compare rankings with the same corpus and questions. |
| Did the vector backend change results? | [vector_backends](vector_backends.py) | Compare FAISS and Chroma scores, filters and citations. Run twice to check persistence. |
| Are unrelated passages returned? | [challenge](challenge.py) | Examine unsupported candidates separately from correct first hits. |
| Did the application answer or abstain correctly? | [answer_evaluation](answer_evaluation.py) | Check both question sets offline, including the resolved edition. |
| Can users ask naturally? | [language_evaluation](language_evaluation.py) | Score single-turn requests by intent, including comparisons and clarifications. |

For example, after changing [citation resolution](../budget_intelligence/retrieval.py),
check both the rank and the final answer.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m evaluation.retrieval_evaluation
& $py -B -m evaluation.answer_evaluation
```

## Natural-language regression baseline

The [40 development cases](language_cases.csv) include earlier HTTP probes,
paired paraphrases and scope boundaries. Several questions intentionally
refer to the same fact. Keep them out of retrieval and model prompts.
Use the first command offline or the second against the running local API
on port 8000. Both disable Gemini. HTTP errors stop the run.

```powershell
& $py -B -m evaluation.language_evaluation
& $py -B -m evaluation.language_evaluation --http
```

Initial BM25 and Chroma HTTP results agreed. These are proposed minimums
for the improved planner. The runner prints failures and exits 1 while
any group misses its minimum. Keep this separate from the passing unit suite.

| Intent | Baseline | Minimum | Required passes |
| --- | ---: | ---: | ---: |
| Financial | 4/12 | 90% | 11 |
| Indicator | 3/6 | 90% | 6 |
| Passage | 2/4 | 75% | 3 |
| Comparison | 0/4 | 75% | 3 |
| Clarification | 0/6 | 80% | 5 |
| Abstention | 8/8 | 100% | 8 |

Targets identify frozen records independently of the application router.
Structured checks require scope labels, exported numeric formatting, units
and citation locators. Passage checks require the full extract and context.
Two future behaviors are deliberately scored today. A `compare` response
should give each scoped amount on its own line and cite both records.
A `clarify` response should identify the missing dimension in `missing_fields`
without citations. A generic refusal fails that check. Review this contract
when introducing typed planner outputs.

These checks measure routing and selected evidence. They cannot verify
every sentence, explanation of refusal or mathematical inference. Equivalent
free-form wording may fail. Review failures manually and use fresh unseen
questions before drawing conclusions about generalization.

## Measure Gemini planning

Run from the repository root with the local key configured. This opt-in
run sends all 40 questions to Google. Each HTTP 429 allows one retry
after three seconds, for at most 80 requests in total.
It sends neither expected answers nor passages. Provider charges may apply.
Sentence selection stays disabled for comparability.

```powershell
& $py -B -m evaluation.language_evaluation --gemini-planner
```

Use `--method chroma` to change the default BM25 retrieval backend or
`--http` against an enabled API. The [planner scorer](planner_evaluation.py)
reuses each response. Fallbacks count as planner misses even when local
answers pass. Check planner requests, fallback count, average end-to-end
latency and both failure lists. A passing run requires the answer thresholds
above plus 90% correct intents, 85% exact plans across all questions,
100% unsupported rejection and 80% correct clarification. Exactness checks
the record keys, narrative scope and role, or requested missing field.
Unsupported cases grade refusal intent only. Review refusal explanations,
comparison calculations and possible overclaims separately.

The planner score measures validated plans after deterministic corrections.
`unadjusted_exact` counts exact accepted plans requiring no adjustments.
`adjusted` counts all questions with a field correction, including later
rejections. It is not a count of recovered answers. `planner_requests`
includes retries. Review `planning.reason` in failed cases to distinguish
schema errors, missing fields and consistency checks. The report omits
raw rejected model output.

Controlled tests supply expected plans to isolate validation and execution.
They do not measure Gemini accuracy. Never add case-specific mappings to
production prompts or retrieval indexes.

### First live Chroma and Gemini run

The application passed 25/40 versus 17/40 offline. This run missed the
acceptance criteria. Financial lookups scored 12/12, indicators 0/6,
passages 1/4, comparisons 2/4, clarifications 2/6 and abstentions 8/8.
Mean end-to-end latency was 4,226 ms across 40 requests, including
fallbacks and local retrieval.

Validated intent and exact plan scores were both 22/40. Eleven plans
failed validation, six requests hit HTTP 429 and one valid unsupported
plan missed a narrative question. Five of the eight correct refusals
used offline fallback. Only three came from validated unsupported plans.
Five indicator cases failed validation and one hit HTTP 429.

The report groups schema and question consistency errors under
`invalid_plan`. It cannot identify the offending field or rule. Separate
these errors before tuning the prompt. Preserve the unfiltered score
when reporting provider failures. The local report is in
`docs/planner-results.json` and is excluded from Git.

### Reliability rerun

After adding explicit field reconciliation and one bounded rate-limit
retry, the same Chroma and Gemini development set scored 35/40. Financial
lookups passed 12/12, indicators 6/6, comparisons 4/4, passages 1/4,
clarification 4/6 and abstention 8/8. The acceptance gate still failed.
Of 32 exact validated plans, 26 needed no correction. Seven questions
had adjusted fields, including one rejected plan. The run made 47 requests
with seven retries and six fallbacks. Mean end-to-end latency was 2,228 ms.
Five correct refusals relied on local fallback after HTTP 429.

Two correctly scoped narrative plans ended in abstention. A third received
an unsupported intent. The two clarification misses were HTTP 503 and
a rejected plan missing the state. The local report is
`docs/planner-reliability-results.json`. Both runs used the same small
development set and different provider conditions. They cannot isolate
the effect of each change or establish generalization.

## Narrative evidence verification

[Thirty development cases](narrative_cases.csv) include 20 answerable
questions and ten scope, delivery or causal challenges. The first command
uses local Chroma. The second sends questions and eligible passages to
Gemini, with at most 30 planner requests, 30 planner retries and 30
verification requests. Charges may apply. Each switch works separately.

```powershell
& .\.venv\Scripts\python.exe -B -m evaluation.narrative_evaluation
& .\.venv\Scripts\python.exe -B -m evaluation.narrative_evaluation --gemini-planner --verify-evidence
```

The [runner](narrative_evaluation.py) uses known scope only to measure
Recall@3. The independent answer path receives the question alone.
Local baseline results were 20/20 Recall@3, 19/20 narrative routes,
7/20 supported answers, 7/7 matching citations and 10/10 safe refusals.
Minimums are 95% recall, 90% positive intent recognition, 80% supported
answers, 100% citation correctness and 100% unsupported refusal.
Failures exit 1. A source substring and answer anchor are proxies for
support. Review qualifications and unsupported claims manually. The set
includes familiar examples and does not establish generalization.

The first combined live run passed at the minimum supported-answer
threshold. It selected 16/20 correct extracts with 16/16 correct citations,
18/20 positive narrative intents, 20/20 known-scope Recall@3 and 10/10
safe refusals. Three misses involved provider errors (two HTTP 503 and
one HTTP 429). One had no eligible passage after filtering. This compares
the combined planner and verifier against the local path, so it cannot
attribute the gain to either component individually. The local report is
`docs/narrative-verification-results.json`.

## Interpretation

### Undated policy discovery

Run `python -B -m evaluation.discovery_evaluation` with the expanded
snapshot and local Chroma. Add `--live` to repeat with Gemini planning and
verification. This can send 18 questions and up to three eligible passages
per verification to Google, with one possible planner retry per question.
Charges may apply. Save the JSON lines locally. The runner reports scores
without enforcing a pass threshold. [Cases](discovery_cases.csv) specify
acceptable sources and answer anchors before search. Review extracts manually.

On first use, offline passed 1/12 answerable and 6/6 refusal cases. Live
passed 1/12 and 5/6. Both found the farm mechanisation objective. Ten
answerable discovery plans lacked a topic and one child-death review
question was classified as unsupported. The scholarship spending request
got a clarification despite unavailable scheme-level facts. No incorrect
amount was returned. Two live refusals were invalid plans. One HTTP 429
retry recovered. The run made 18 planner calls and one verifier call.

A separate diagnostic supplied the expected state and sector, searched
description passages across editions with the original question alone,
and found the expected source in the first three for 11/12 questions.
The equipment access paraphrase ranked fourth. This isolates ranking
under known scope and does not establish answer quality. The initial
local log is `docs/discovery-live.jsonl`. Treat subsequent runs on this
set as development checks.

### Optional topic rerun

The discovery planner now accepts a validated state and sector without a
search phrase. Run the same command with `--holdout` for the [12 additional
questions](discovery_holdout.csv). Only add `--live` to send these questions
and eligible excerpts to Gemini. The first holdout run is recorded below.
Treat repeated use as regression testing.

| Set | Offline answers | Live answers | Live refusals |
| --- | --- | --- | --- |
| Original | 1/12 | 7/12 | 6/6 |
| Additional | 0/8 | 4/8 | 4/4 |

Scores include provider failures. On the original set, three answerable
requests failed after HTTP 429 and one plan lacked a year. A relevant
machinery financing excerpt from TS21farm fell outside the prespecified
aliases and remains a miss. On the additional set, three positive plans
lacked a year and one was classified as unsupported. Of ten correct
refusals, three used provider-error fallbacks and two rejected invalid
plans. No unsupported amounts or programme effects were returned.
Local logs are `docs/discovery-optional.jsonl` and `docs/discovery-holdout.jsonl`.

Use `--ranks` without live mode, with or without `--holdout`, to supply
known state and sector and rank the original wording. Three candidates
covered 11/12 and 8/8. Five covered 12/12 and 8/8, increasing total
candidate passages from 60 to 98. This local diagnostic measures rank
coverage only. Live verification still receives at most three passages.

### Candidate reuse and direct verification

The same two sets are now development checks. Each row includes a
`request_id` for joining DEBUG events and a `decision` that distinguishes
provider failures from explicit refusals. Group counts include the decision
path even if local fallback returned an answer. Keep strict source matching
unchanged when reviewing alternate citations.

| Metric | Previous traced run | Direct verification |
| --- | ---: | ---: |
| Offline supported answers | 1/20 | 7/20 |
| Live supported answers | 11/20 | 18/20 |
| Live expected refusals | 10/10 | 9/10 |
| Planner attempts including retries | 38 | 21 |
| Verification requests | 15 | 22 |
| Mean live seconds per question | 2.50 | 1.86 |

Each live request searched at most once. Both child-death review questions
returned AP Survey page 239. The machinery question returned a relevant
alternative outside the accepted sources. A seed supply question hit HTTP
429. Three of nine live refusals relied on provider errors. A scholarship
payment question received a clarification. After the run, a financial
scope guard rejected that recorded clarification in a controlled replay.
The table retains the live result. Provider conditions varied across runs,
so the speed and accuracy changes cannot be attributed to routing alone.

Local files are `docs/discovery-reuse-original.jsonl`,
`docs/discovery-reuse-holdout.jsonl` and `docs/discovery-reuse-trace.jsonl`.
Use fresh independently worded questions before estimating generalization.

### Earlier benchmarks

The original 33 development questions and freeze manifest are local.
The [challenge set](retrieval_challenge.csv) adds 12 paraphrases and
12 unsupported requests. Its failures informed the support rules, so
both sets measure regressions. Neither establishes generalization.
The answer runner does not call Gemini or grade generated planning prose.

Never index questions, rubrics or generated answers. A matching citation
can still fail to support the requested claim. Keep raw retrieval results
separate from [application decisions](../budget_intelligence/README.md).
For evidence integrity, compare the structured exports using
[structured_evaluation.py](structured_evaluation.py) and check the frozen
passage, retrieval and question hashes with
[retrieval_evaluation.py](retrieval_evaluation.py). Stop on a missing
input or a mismatch. These checks do not certify a public release.
