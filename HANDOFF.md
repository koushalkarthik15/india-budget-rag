# Handoff: Phase 5.1 complete, Phase 6 pending approval
Status: Phase 5.1 frozen; retrieval evaluation not started.
Read [latest evidence](docs/phase-5.1/README.md) and [verification](_shared/quality-gates.md).
Read the [cleanup inventory](docs/cleanup.md). Three inbox duplicates and
both external project.zip backups were removed. All 1,290 originals remain
in downloads/. Keep the working extracts. No further deletions authorized.
Legacy root scripts and report retired. Review the Git index before committing.
Next proposed task: evaluate a lexical retrieval baseline on the frozen
questions. Keep SQL, indicator and abstention routes separate. Never index
the questions. Resolve year-specific citations before scoring retrieval.
Do not stage bulk data. Confirm the next development phase with the owner.
Return to [pipeline](CONTEXT.md) for affected checks.

## Cleanup finding
The initial scan flagged target `r` in
`data/processed/documents/2017Mal-a4b9db70bc09.md`. Line 635 contains
garbled text, likely an accidental Markdown link. Its Kerala 2017 source is
outside the MVP. No document was changed.
Routine link checks treat data/ and downloads/ as targets, not routing notes.
