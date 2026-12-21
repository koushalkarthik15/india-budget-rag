# Phase 0 baseline | Ready for review

**Decision:** keep the corpus and repair the pipeline in a separate phase. Do not index, purge, or infer official coverage yet. This checkpoint certifies local byte preservation, not financial accuracy. See [risks and tests](risks.md), [restore instructions](runbook.md) and [phase gates](../phases.md).

## Preservation certificate

Verification completed 2026-12-21 19:51:58 UTC per host clock. Windows, Python 3.12.0. Working tree: OneDrive/Desktop/karthik-proj/budget-rag-dataset under the user profile, not the earlier Documents location.

| Item | Value |
| --- | --- |
| Local bundle | %USERPROFILE%/budget-rag-preservation-phase-0 |
| Original file count | 48,076 |
| Original bytes | 5,858,273,184 |
| ZIP bytes | 5,481,590,790 |
| ZIP SHA-256 | 2ea010a3c063ec532d57026261c319bff9e5d5282713aca161936d03aa55a7aa |
| Inventory SHA-256 | 60449946eff578080be02846be5c9c5c2f4e7f9e46b56f0c5706fe144a1bcf76 |
| Verification | Ordered paths and every decompressed file digest matched |
| Restore drill | 5/5 selected members extracted and matched SHA-256 |

Drill: first nonempty matching file in archive order for downloads PDF, crawl manifest CSV, chunk JSONL, scraper Python and config YAML. This is not a full filesystem restore. The archive predates documentation changes and excludes .git. The local backup is not independent disaster recovery. No Git commit was made because the active worktree belongs to a parent directory.

## Source reconciliation

Downloads contain 1,287 PDF and 3 XLSX paths. The 31 quarantined files comprise 16 PDFs, 13 XLS and 2 CSVs. These are extensions, not content validation. Across both folders, 1,321 files correspond to 1,313 distinct SHA-256 values. Eight groups have two members each. Removing extra copies would reclaim only 24,800,826 bytes and could break provenance. None removed.

| Inventory | Rows | Distinct literal URLs | Repeated rows beyond first URL |
| --- | ---: | ---: | ---: |
| Crawl | 1,426 | 1,217 | 209 |
| Processing | 1,393 | 1,223 | 170 |

All crawl paths exist. All crawl URLs appear in processing history, but six processing URLs are absent from the current crawl inventory. 73 downloads lack a current exact crawl path. 28 processing rows have missing paths (4 success, 24 failed); all have filename candidates. These counts describe different sets and should not be added. Use audit/missing.csv and unlisted.csv for manual reconciliation; never auto-link by basename.

331 failed rows span 188 distinct URLs. 27 also have a success, leaving 161 URLs with failure records only. The 1,062 successful records have 1,062 distinct URLs; 74 produced zero chunks. Therefore 988 of 1,223 processing URLs have recorded nonzero output. These are not necessarily unique publications or relevant budget documents.

## Jurisdiction baseline

Display labels collapse a trailing " Budget" only. Empty, missing type and missing year refer to successful rows. Source labels were not edited.

| Jurisdiction | Rows | URLs | Success | Failed | Empty | No type | No year | Chunks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Andhra Pradesh | 870 | 722 | 614 | 256 | 36 | 506 | 139 | 52,364 |
| Karnataka | 1 | 1 | 1 | 0 | 1 | 1 | 1 | 0 |
| Kerala | 134 | 134 | 134 | 0 | 17 | 128 | 31 | 21,582 |
| Tamil Nadu | 54 | 54 | 54 | 0 | 15 | 45 | 0 | 5,708 |
| Telangana | 286 | 264 | 217 | 69 | 5 | 174 | 134 | 16,990 |
| Union | 48 | 48 | 42 | 6 | 0 | 20 | 0 | 1,669 |
| Total | 1,393 | 1,223 | 1,062 | 331 | 74 | 874 | 305 | 98,313 |

Karnataka has no usable chunk output. Andhra Pradesh dominates volume and includes pay commission material requiring relevance review. Zero recorded failures in Kerala and Tamil Nadu conceal 32 empty successes. Do not extrapolate archive completeness from these counts.

## Processing and evidence

- Failure labels: 294 timeouts, 28 non-PDF skips, 6 zero-page errors and 3 crashes. These are historical reasons, not independent diagnoses. 307 failed rows have their recorded file locally. Prioritize bounded retry on copies after checking for later successes.
- 1,062 Markdown, 1,062 metadata JSON and 1,062 chunk JSONL files. 43,496 processed CSVs include the processing manifest and 43,495 table exports. A file count does not establish correct table alignment or one-to-one document linkage.
- The archive audit parsed 98,313 JSONL lines, all nonblank in content; 5,519 exceed 1,000 by stored token count. No retokenization or semantic verification. Zero had page, page_number, page_start, pages or page_range at top level or in metadata. Do not invent citations.
- 82.3% of successful rows lack type and 28.7% lack year. Distinguish publication date, fiscal year and estimate period when cleaning. Existing successful status is not quality approval.

## Cleanup ledger and hold point

Moved .pytest_cache, scraper/__pycache__ and tests/__pycache__ outside the working tree into bundle/cache/{pytest,scraper,tests} after checking hashes. Updated .gitignore for actual artifact paths and README for the current CLI. Retained package metadata, historical report, application, tests, configuration, manifests, raw and derived files. No site crawl, source deletion, reprocessing, installation or Git mutation. No automated fixes.

Tests: 3 passed, 6 failed, 1 collection error. The validator blocks processing. The project is preserved but not executable end to end. Before Phase 1, review [risk register](risks.md), choose an isolated version-control boundary and retain a second backup on independent storage. Phase 1 has not started.
