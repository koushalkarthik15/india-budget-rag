# Budget Intelligence application

Start with the behavior you want to change. The [root README](../README.md)
has setup and request examples. The [evidence rules](../README.md#evidence-design)
apply to every interface.

| Behavior | Implementation | Focused checks |
| --- | --- | --- |
| HTTP inputs, errors and Gemini permission | [api.py](api.py) | [API tests](../tests/test_api.py) |
| Stateless financial and indicator replies | [conversation.py](conversation.py) | [Conversation tests](../tests/test_conversation.py) |
| Opt-in interpretation and scope checks | [query_planner.py](query_planner.py) and [answers.py](answers.py) | [Planner tests](../tests/test_query_planner.py) |
| Financial stages, comparisons and indicator periods | [analytics.py](analytics.py) | [Analytics tests](../tests/test_analytics.py) |
| Intent, eligible roles and edition resolution | [retrieval.py](retrieval.py) | [Retrieval tests](../tests/test_retrieval.py) |
| Equivalent wording and unsupported qualifiers | [retrieval.py](retrieval.py) and [answers.py](answers.py) | [Lookup language tests](../tests/test_lookup_language.py) |
| BGE encoding, FAISS and rank fusion | [semantic.py](semantic.py) | [Semantic tests](../tests/test_semantic.py) |
| Persistent collection and native filters | [chroma.py](chroma.py) | [Chroma tests](../tests/test_chroma.py) |
| Answer support and optional sentence selection | [answers.py](answers.py), [gemini.py](gemini.py) | [Answer tests](../tests/test_answers.py) |
| Optional semantic evidence verification | [evidence_verification.py](evidence_verification.py) | [Verifier tests](../tests/test_evidence_verification.py) |
| Proposed targets, supporting trends and drafts | [okrs.py](okrs.py), [planning.py](planning.py) | [OKR tests](../tests/test_okrs.py), [Planning tests](../tests/test_planning.py) |

## Request flow

Successful answers expose `planning_scopes` for the studio. An indicator
may include a baseline period. A financial year is never substituted for
an indicator period. The local preview and contextual proposal both use
[planning.context](planning.py). The backend rebuilds the evidence at
submission so the client cannot supply financial values or policy text.
The studio displays the evidence returned with the draft. See
[handoff tests](../tests/test_planning_journey.py).

```mermaid
flowchart TD
    A[API or CLI] --> B{Request}
    B -->|Question| T{Recognized local turn?}
    T -->|Missing detail| Q
    T -->|Structured reply| D
    T -->|Compare| M
    T -->|Fresh single turn| P{Planning enabled?}
    P -->|No or provider unavailable| C{Local route}
    P -->|Yes| V{Validate Gemini plan}
    V -->|Invalid or unsupported| F
    V -->|Ambiguous| Q[Ask for missing fields]
    V -->|Comparison| M[Compare two verified records]
    V -->|Structured| D
    V -->|Narrative| E
    C -->|Amount or indicator| D[Exact structured lookup]
    C -->|Narrative| E[Chroma search and edition resolution]
    C -->|Unsupported| F[Abstain]
    E --> VQ{Verify candidates?}
    VQ -->|No| G{Passage supports request?}
    VQ -->|Yes| VS[Filter eligible passages and select sentences]
    VS -->|Unavailable or malformed| G
    VS -->|Blocked or unsupported| F
    VS -->|Validated indices| VE[Original cited extract]
    G -->|No| F
    G -->|Yes| H[Cited excerpt or optional Gemini selection]
    B -->|Proposed OKR| I[Validate indicator and compute key result]
    I --> J{Context requested?}
    J -->|Yes| K[Add spending, observations and eligible policy]
    K --> L[Proposal for review]
    J -->|No| L
```

The planner accepts keys only. No SQL or financial amounts come from the
model. A comparison changes one dimension within an RBI group. Years run
forward and a stage comparison starts at BE. The quantitative vocabulary
guard rejects unknown qualifiers to reduce accidental scope expansion.
This can reject legitimate phrasing. Review changes to that vocabulary
against unsupported district, scheme and mixed-period questions. The model
can still misinterpret language within permitted scopes. Check the returned
plan against the question. Existing narrative support checks still apply.

In [reconcile](query_planner.py), a single explicit reporting period or
spending stage can fill a missing value. The planner never replaces a
conflicting value. Clarification removes already identified dimensions
and indicator plans discard a redundant matching sector. All adjusted
plans must still pass the same consistency checks. Inspect
`planning.adjusted_fields`, `planning.reason` and `planning.attempts`
to diagnose a response. A rate limit gets a single three-second wait
and retry. This bounds delay but cannot resolve exhausted daily quotas.

### Follow-ups and evidence boundaries

When the planner proposes a narrative description without a year,
[undated_description](query_planner.py) checks the question before
switching to discovery. Explicit dates, editions, audits and listings
retain their original constraints. The discovery plan must pass scope
and evidence checks. A validated financial or indicator request missing
only the year asks for it and returns the known keys for the next turn.

For undated initiative questions, [discovery_plan](retrieval.py) requires
one state and a recognizable topic. Search spans the enabled corpus while
retaining state, sector and description filters. [discovery_supported](answers.py)
checks topic words against the passage for local answers.
The response cites one source. Explicit editions retain their own filters.

If state and sector are already resolved, the application searches once.
With verification enabled, a failed local vocabulary check sends up to three
eligible ranked candidates directly to the verifier. A refusal is final.
If verification fails, only a passage that passed the local check can be
shown. The local check normalizes common terms such as hiring and hire,
and requires coverage of the remaining topic words. This is a heuristic
and can miss paraphrases or misunderstand relationships between words.

For unfamiliar scopes enable both query planning and evidence
verification. [Query planning](query_planner.py) can propose a sector and
optional short search phrase for one explicit state without a date. When
the phrase is absent, search uses the original question alone. Explicitly
invalid phrases or conflicting scopes still fail validation. The phrase
affects ranking only. Verification sends the original question and up to
three eligible passages to Gemini. A valid selection returns source sentences
and the local citation. An explicit refusal ends the request. If verification
fails, only a locally supported passage can be returned. Planning alone
sends only the question and cannot authorize a semantic match by itself.
The verifier can misread qualifiers. Inspect the source before relying on it.
See [controlled tests](../tests/test_semantic_discovery.py).

For example, with `BUDGET_PUBLICATIONS=1`, ask "What initiatives has
Telangana described for reducing infant mortality?" The 2023 Outlook
describes an aim of KCR Kit on physical page 167. This does not establish
its effectiveness. After an infant mortality observation, the short
follow-up "What initiatives has the government introduced to address this?"
uses the state and topic without treating the observation year as an
edition. See [discovery tests](../tests/test_discovery.py).

Only the client holds scope. Pass the last response's `follow_up` object
on the next turn, or null for a fresh session. [Conversation resolution](conversation.py)
extracts state, sector, stage and period independently of word order.
Clarifications retain validated fields. Relative years move one position
in the selected calendar, financial, crop or school series. Incompatible
units and out-of-range changes cannot produce a record. Each lookup
re-reads evidence. Full standalone questions route independently.
Comparisons, refusals and narrative extracts end inheritance.

For example, after asking about Telangana education spending, say
"Keep the year and switch to revised estimates." After an infant mortality
lookup, "the following calendar year" advances the observation. A policy
question about "that rate" can inherit the state and subject locally
without treating the observation year as a source edition.

When query planning is enabled, unresolved relative requests can use
one Gemini classification call. Only the new question is sent for this
step. The allowed operations are one period forward or back, the other
state and switching spending stage. The proposed operation must agree
with the current wording. Python applies it to the previous validated
keys. Unclear or conflicting model edits ask for clarification. See
[conversation regression checks](../tests/test_context_updates.py).
This does not resolve arbitrary pronouns or combine multiple sources.

For empty BM25 searches the assistant retries with existing vocabulary
bridges. Raw index scoring remains unchanged. The original question drives
delivery and eligibility checks. Local selection considers up to three
eligible hits. A request for actual delivery cannot be answered by a
description of intended provision. These language rules are conservative
heuristics. Verification distinguishes an empty candidate set from a
blocked request and an explicit unsupported decision.

## Tracing a question

Set the environment variable before starting the API, CLI or evaluation.
The default is off. In PowerShell, try a local question without Gemini.

```powershell
$env:BUDGET_LOG_LEVEL = 'DEBUG'
& .\.venv\Scripts\python.exe -B -m budget_intelligence.answers --method bm25 --expanded 'How is Telangana addressing school dropouts?'
Remove-Item Env:BUDGET_LOG_LEVEL
```

[Diagnostics](diagnostics.py) writes one JSON object per event to stderr.
It creates no log files. CLI results stay on stdout. For API calls, find
the response header `X-Request-ID` in the browser network panel and match
its value to `request_id` across events. Concurrent requests have separate
IDs. Timings use milliseconds.

- `INFO` shows routing, planner validation, retries, candidate counts,
  verification, answer routes and HTTP status. A nested local fallback
  shares the same ID. Look at the last answer event for the final route.
- `DEBUG` also includes the first three ranked source aliases, the aliases
  actually sent for verification (`verification_sources`) and the selected
  source. These identifiers may reveal subject matter.
- Compare `proposed_intent`, `proposed_kind`, `proposed_fields`, `adjusted_fields`
  and `intent` on the planner event. An invalid plan has no accepted intent.
  Schema failures can occur before the proposed intent is safe to record.
  The API's `planning` object also contains the proposed field names for
  schema-valid plans, even with tracing off.

These events omit question text, passage contents, free-form topics,
credentials, raw model responses and exception messages. Server access
logs and evaluation reports have separate settings and may contain inputs.

## Change safely

For a wrong-year citation, trace `plan` in [retrieval.py](retrieval.py),
`scope_filter` in [chroma.py](chroma.py) and `LexicalIndex.candidates`
before changing the prompt. AP education shares one vector across editions.
The 2022-23 citation must resolve to physical page 37 and 2023-24 to page 40.

Check the affected tests and [evaluation runner](../evaluation/README.md).
Keep financial calculations and proposal targets in Python. A provider
failure falls back to the local excerpt or proposal template. An explicit
unsupported selection abstains. Evidence integrity failures stop the request.
