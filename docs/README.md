# Budget intelligence | Engineering handbook

Start with [the Phase 0 findings](phase-0/report.md), [preservation and restore](phase-0/runbook.md) and [delivery gates](phases.md).
This handbook supersedes the readiness assessment in the legacy root report. It does not certify the existing PDFs, tables, or chunks for financial answers.

## Operating contract

- Keep original bytes, source URLs and acquisition context. Never replace a document simply because its URL repeats. A revised publication is a version, not necessarily a duplicate.
- Treat downloads/ as source evidence, data/manifests/ as the historic crawl inventory, data/corrupted_pdfs/ as a review queue, and data/processed/ as derived legacy output. Do not run purge_corrupted.py to tidy the project. Do not rerun bulk jobs against the only working copy.
- The root scripts and scraper package predate the phase gates. The discovery command is not a complete processing workflow. No phase described here implies a new command exists.
- Preserve source evidence separately from derived claims. A budget estimate is not actual expenditure; expenditure alone is not achievement. Unknown is not zero. Keep official targets distinct from inferred objectives.
- Keep raw data, caches, logs, local environments and machine-specific inventories out of source commits. Store reviewed aggregate metrics and engineering decisions in docs. Never stage from the parent repository.
- Report changes in rows, distinct URLs, distinct byte hashes, eligible document versions and verified publications separately. Never report completeness using only discovered links as the denominator.

## Phase record template

For each phase create a dated report with owner, start/end UTC, scope, accepted input snapshot and code revision, runtime, commands, fixtures, external sources and access dates. Record expected versus actual counts by jurisdiction, excluded items and reasons, unresolved risks, tests, changed paths, rollback steps and approval decision. Include artifact hashes and link to machine-readable exceptions; avoid private local paths in public exports.

Use one of: planned, active, blocked, ready for review, accepted. Keep older reports append-only. Decisions that change schema, sources or evidence policy need a note explaining alternatives, tradeoffs and migration. Do not advance just because a script returned success.
