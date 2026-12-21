# Budget RAG dataset

Python 3.12 project for collecting and preparing Indian government budget evidence. **Phase 0: preservation and review.** The legacy pipeline is not cleared for bulk execution or financial answers.

## Start here

- [Phase 0 findings and decision](docs/phase-0/report.md)
- [Backup verification, restoration and cleanup policy](docs/phase-0/runbook.md)
- [Engineering handbook](docs/README.md)
- [Phase-by-phase acceptance criteria](docs/phases.md)
- [Historical processing report](report.md) (predates the baseline; not a readiness certificate)

## Project map

| Path | Purpose |
| --- | --- |
| configs/ | Six source configurations and a [template](configs/site_template.yaml) |
| scraper/ | Discovery, download, extraction, metadata and chunking components |
| tests/ | Mixed pytest and unittest suite; known failures documented above |
| downloads/ | Original downloaded files. Do not delete or rename. |
| data/manifests/ | Legacy crawl inventory |
| data/corrupted_pdfs/ | Review queue, including non-PDFs. Not proven corrupt. |
| data/processed/ | Historical derived outputs, not a validated release |
| docs/ | Operations, phase gates and review findings |

## Safe inspection

Use Python 3.12 in an isolated environment. Dependencies are declared in pyproject.toml; the preserved global environment list is diagnostic, not a lock file. Do not run the legacy batch scripts against the baseline. In particular, purge_corrupted.py can rewrite the manifest. The scraper CLI is discovery-oriented; it does not implement the old README's dry-run flag. Running discovery may write manifests. Use only separate fixture outputs until Phase 1 passes.

Check the repository boundary before staging anything. The baseline project inherited a parent Git worktree; do not commit unrelated parent files.
