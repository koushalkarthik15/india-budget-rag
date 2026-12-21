# Risk register and reproducibility notes

## P0: blockers before bulk operation

| Evidence | Consequence | Required decision |
| --- | --- | --- |
| scraper/validator.py:69 raises IndentationError; process_all.py imports it | Bulk processing cannot start reliably | Repair import and validate boundary conditions in Phase 1 |
| Git discovery reached a parent worktree; local .git was empty | Staging may expose unrelated work or private data | Choose a dedicated repository boundary before committing; do not repurpose the parent index |
| Legacy purge script rewrites the crawl manifest; processed history and current crawl inventory diverge | Repeated cleanup can remove source references | Keep immutable inputs and record exceptions separately |
| Snapshot is local on the same drive | No protection from disk loss | Copy the complete verified bundle to independent storage before destructive work |

## Reproduction

At project root, using the existing Python 3.12 installation:

~~~powershell
python -B -m pytest -p no:cacheprovider --continue-on-collection-errors -q --tb=short
~~~

Observed 3 passes, 6 failures and 1 collection error. This was not a passing build. The earlier unittest-only count is not comparable: pytest also collects function tests. Bytecode and pytest cache writes were disabled. Some tests attempted network access. Do not assume a clean virtual environment reproduces the global packages.

| Test | Baseline observation | Phase 1 investigation |
| --- | --- | --- |
| test_validator.py | Collection error | Fix syntax and exercise invalid, oversized and recoverable inputs |
| test_chunker_heading_split | Requests exception | Isolate tokenizer resource loading before judging splitting behavior |
| test_chunker_preserves_tables | Requests exception | Use cached or fixture tokenizer and test oversized tables |
| test_loads_yaml_and_resolves_relative_paths | Failed | Reconcile accepted YAML and runtime path policy |
| test_extracts_document_links_from_html | Failed | Check fixture and actual selector/config contract |
| test_writes_csv_and_jsonl_manifest | KeyError: document_id | Decide stable ID and output contract, then test actual exports |
| test_parser_fallback | Mock target pymupdf4llm absent | Test current parser behavior, not historical imports |

## P1: data integrity

- One URL can have multiple attempts and multiple editions. Do not calculate site coverage or recovery percentage from attempts.
- Legacy parser combines text across pages; stored chunks lack the checked page keys. Re-extract from original PDFs rather than fabricating page numbers from chunk position.
- A file in corrupted_pdfs is not automatically corrupt. Large PDFs and spreadsheets need format-aware triage.
- Existing tables are outputs, not validated financial facts. Check units, sign, column alignment and financial year before using amounts.
- Blank metadata and inconsistent jurisdiction labels invalidate naive filters. Retain raw labels alongside reviewed canonical values.
- Neither archive integrity checks nor nonempty JSONL guarantee meaningful text, budget relevance or correctness. No official site completeness, OCR accuracy or RAG quality claim is made.
