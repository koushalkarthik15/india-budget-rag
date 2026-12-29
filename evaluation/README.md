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

For example, after changing [citation resolution](../budget_intelligence/retrieval.py),
check both the rank and the final answer.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B -m evaluation.retrieval_evaluation
& $py -B -m evaluation.answer_evaluation
```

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
