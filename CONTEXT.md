---
kind: pipeline
---
# Evidence pipeline: choose a verification stage

- [01_preservation](stages/01_preservation/CONTEXT.md): Check the preserved inventory.
- [02_acquisition](stages/02_acquisition/CONTEXT.md): Reconcile original acquisition receipts.
- [03_coverage](stages/03_coverage/CONTEXT.md): Check the MVP sample.
- [04_metadata](stages/04_metadata/CONTEXT.md): Check catalog routing.
- [05_extraction](stages/05_extraction/CONTEXT.md): Check native staging.
- [06_structured_finance](stages/06_structured_finance/CONTEXT.md): Compare validated SQL with export.
- [07_outcomes](stages/07_outcomes/CONTEXT.md): Check descriptive indicators.
- [08_evidence_validation](stages/08_evidence_validation/CONTEXT.md): Verify the baseline freeze.
- [09_narrative_corpus](stages/09_narrative_corpus/CONTEXT.md): Verify the retrieval freeze.

These are verification steps, not phase numbers or a rebuild dependency chain.
Finance and outcomes use independent sources, not OCR. Stage 08 joins evidence.
Existing products stay in data/ because registries and scripts pin their paths.
Only verdicts live under stage output/. Historical phases retain their own names.
Use [gate rules](_shared/quality-gates.md) before accepting a handoff.
