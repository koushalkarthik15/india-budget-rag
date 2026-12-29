# Evaluation guide

Choose a runner by the behavior under investigation. Run from the
repository root with the [local prerequisites](../README.md) available.
Each module prints a JSON report. Read the individual failures before
accepting a change.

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

## Interpretation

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
