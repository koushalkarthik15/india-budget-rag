# Delivery gates and evidence plan

Only Phase 0 is authorized. Each gate is a review decision, not a trigger to run the next job. Proposed quality thresholds below apply to approved material, not the legacy dataset.

## 0. Preserve, clean, establish baseline

Capture every project file except repository internals before changing the working tree. Hash originals and compare the decompressed archive to the file inventory. Inspect raw, quarantined and derived data separately. Keep a reversible ledger of housekeeping, test failures, runtime versions, recovery procedure and exclusions. Exit with verified local recovery material and explicit residual risks. A second physical copy is recommended before any destructive action.

## 1. Stabilize contracts, pipeline and tests

Start with isolated fixtures, not the real corpus. Reproduce validator import failure, config and crawler contract drift, manifest columns, parser mocking and tokenizer network dependency. Decide the canonical schema before adjusting tests. Preserve discovery-only behavior. Separate URL identity, content version, acquisition attempt and processing attempt. Use transactional state, deterministic keys and atomic writes; export human-readable CSV and JSONL.

Test redirects, duplicate links, filtering, retries, interruption, resumption, changed content, zero text, parser exceptions and malformed documents. Pin an isolated Python 3.12 environment and keep tokenizer assets available offline. Exit: passing offline suite, deterministic smoke fixture twice, interrupted run resumes, no downloads during discovery and no writes to legacy evidence. Roll back by discarding only the isolated test outputs.

## 2. Establish coverage

Audit Karnataka, Union, Telangana, Andhra Pradesh, Kerala and Tamil Nadu independently. Begin with FY 2021-22 through 2025-26, track 2026-27 separately. Record authoritative index URL, date checked, page evidence, publication name, edition, language, financial year, volume, expected components and local match. Include speeches, budget summary, annual statement, demands for grants, receipts and expenditure. Track outcome and audit sources separately.

Distinguish available, partial, inaccessible, not published with evidence, missing locally and unknown. Measure against the published inventory; do not infer archive coverage from download counts. Exit: reviewable matrices for every jurisdiction and year, unresolved gaps assigned, acquisition scope approved before collection. Preserve older versions.

## 3. Normalize metadata

Build a new versioned catalog with raw values retained. Map jurisdiction aliases and distinguish Union from state. Separate FY start/end, publication date, table reference year and estimate basis (BE, RE, actual). Classify document family, department, grant, volume, language, edition and relevance. Prefer official index and cover evidence over filenames. Store provenance, confidence and review status per inferred field.

Group exact hashes, retain all links and compare different hashes at one URL before merging. Review ambiguous cases manually. Exit: every approved item has a jurisdiction, source, hash and version; target 98% FY and 95% type completeness with audited accuracy. Never fill missing values merely to hit a target. Keep the prior catalog for reversal.

## 4. Recover and classify failures

Queue failed attempts, successful empty outputs and missing-path matches. Verify candidate identity before relinking. Check actual file signatures; route spreadsheets separately. Test native page extraction with bounded time and memory, then OCR only when justified. Benchmark English and relevant regional scripts on representative pages. Preserve page images and diagnostics where permitted. A timeout is not proof of corruption.

Run isolated workers on copies. Record parser version, limits, attempt history, page-level errors, OCR language and recovered text quality. Exit: every exception classified, original preserved, silent empty successes eliminated, recovery rate reported per reason and jurisdiction. Reapply Phase 3 to recovered records.

## 5. Validate financial evidence

Extract by physical page and retain printed page labels separately. Link narrative chunks to exact document versions and ranges. Split tables by row group with repeated headings, units and footnotes. Record typed financial facts separately with source page, row, column, fiscal period, basis, currency and scale. Require deterministic chunk IDs, content hashes and tokenizer version.

Check all records for valid structure, nonblank content, resolvable page and URL, input bounds and duplicates. Sample across jurisdictions, years, languages, tables, native text and OCR. Review financial signs, decimals, lakh/crore scaling, totals and year alignment against original pages. Report sample size and errors, not just percentages. Exit: 100% provenance and model-limit compliance, target at least 98% sampled citation correctness, disputed figures withheld. No embedding before sign-off.

## 6. Hybrid retrieval

Freeze a versioned approved release and evaluation set. Compare lexical, vector and combined retrieval with metadata filters. Route calculations to structured queries, not model arithmetic. Require source-page links and abstention on inadequate or conflicting evidence. Evaluate recall, citation accuracy, numeric correctness, latency and cost against a simple baseline. Keep the previous index available for rollback.

## 7. Objectives and key results

Represent commitments, responsible bodies, targets, baselines, reporting periods and verified outcomes with independent evidence. Distinguish official commitments from proposed indicators. Never treat spending as outcome attainment. Exit: reviewed examples of achieved, unmet, conflicting and unknown outcomes with traceable evidence for each status.

## 8. Release and evaluation

Prepare a held-out benchmark covering factual, numeric, cross-year, interstate, policy, outcome, unanswerable and contradictory questions. Track failure rates by source and language. Require reproducible builds, restore drill, access controls, safe treatment of retrieved text, monitoring, release notes and rollback rehearsal. Release only after evidence review; record limitations in the user interface.
