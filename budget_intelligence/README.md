# Budget Intelligence application

Start with the behavior you want to change. The [root README](../README.md)
has setup and request examples. The [evidence rules](../README.md#evidence-design)
apply to every interface.

| Behavior | Implementation | Focused checks |
| --- | --- | --- |
| HTTP inputs, errors and Gemini permission | [api.py](api.py) | [API tests](../tests/test_api.py) |
| Financial stages, comparisons and indicator periods | [analytics.py](analytics.py) | [Analytics tests](../tests/test_analytics.py) |
| Intent, eligible roles and edition resolution | [retrieval.py](retrieval.py) | [Retrieval tests](../tests/test_retrieval.py) |
| BGE encoding, FAISS and rank fusion | [semantic.py](semantic.py) | [Semantic tests](../tests/test_semantic.py) |
| Persistent collection and native filters | [chroma.py](chroma.py) | [Chroma tests](../tests/test_chroma.py) |
| Answer support and optional sentence selection | [answers.py](answers.py), [gemini.py](gemini.py) | [Answer tests](../tests/test_answers.py) |
| Proposed targets, supporting trends and drafts | [okrs.py](okrs.py), [planning.py](planning.py) | [OKR tests](../tests/test_okrs.py), [Planning tests](../tests/test_planning.py) |

## Request flow

```mermaid
flowchart TD
    A[API or CLI] --> B{Request}
    B -->|Question| C{Route}
    C -->|Amount or indicator| D[Exact structured lookup]
    C -->|Narrative| E[Chroma search and edition resolution]
    C -->|Unsupported| F[Abstain]
    E --> G{Passage supports request?}
    G -->|No| F
    G -->|Yes| H[Cited excerpt or optional Gemini selection]
    B -->|Proposed OKR| I[Validate indicator and compute key result]
    I --> J{Context requested?}
    J -->|Yes| K[Add spending, observations and eligible policy]
    K --> L[Proposal for review]
    J -->|No| L
```

## Change safely

For a wrong-year citation, trace `plan` in [retrieval.py](retrieval.py),
`scope_filter` in [chroma.py](chroma.py) and `LexicalIndex.candidates`
before changing the prompt. AP education shares one vector across editions.
The 2022-23 citation must resolve to physical page 37 and 2023-24 to page 40.

Check the affected tests and [evaluation runner](../evaluation/README.md).
Keep financial calculations and proposal targets in Python. A provider
failure falls back to the local excerpt or proposal template. An explicit
unsupported selection abstains. Evidence integrity failures stop the request.
