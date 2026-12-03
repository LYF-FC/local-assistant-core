# Plan — spec 078

1. **Stack and commands (R1, R2).** Add the existing `pdf-ingestion.override.yml` to the script's compose list, the kill and restart lists and `reset`; add `pdf-worker stop|start` with a flag file (like the outage flag) re-applied after every `up`; `status` and the printed guide say what is real and what is not.
2. **Fixtures (R3).** `paper_fixtures.py` builds the PDFs and `.eml` files byte-for-byte from committed inputs; the scan raster was rendered once by Poppler from the P2 lines (20 pt, 100 dpi) in the repository's own worker image and degraded by a documented stdlib function (low contrast, blurred Total line). SHA-256 values live in the script and are tested.
3. **Wording and badge (R4, R5, R7, R8).** One pure module `pdf-extraction.ts` (states → badge, explanation, guard predicate, the Unknown sentence) used by the documents list and detail, the filing plan and the filing panel; vitest asserts meanings, never OCR text.
4. **Original view (R6).** `original-pages.ts` lazily imports `pdfjs-dist` (6.5.438, exact) and draws up to 3 pages to canvases; `OriginalPages.tsx` hosts them. The CSP (`script-src 'self'`) is unchanged; the worker and fixed non-WASM codec files are same-origin assets. Rejected alternative: render pages in `pdf_worker` with `pdftoppm` behind a new API route (a backend and worker change outside the brief).
5. **Checks (R9).** Checker commands, a Playwright spec with two phases, PostgreSQL tests with injected worker replies (D7 regression, wrong value, scope refusals), script tests.
6. **Docs and status.** Guide section, spec records and the master gate entry; when evidence pointers change, reconcile only the affected register rows and register-row fingerprint, then regenerate derived views without changing feature IDs or the historical snapshot anchor.

## Bounded original-view follow-up plan (1 December 2026)

Specify/clarify: extend R6's engineering guard to non-resolving pdf.js engine loading and entirely white/transparent rendered output; keep general legibility, A-4 and acceptance open. The render invocation receives already-fetched bytes; do not promise an HTTP-fetch deadline.

Plan: start the 20-second deadline before engine/module loading; preserve the bounded cleanup (up to 500 ms) and abort paths. After rendering, refuse entirely white/transparent output within the existing canvas bounds. No OCR/semantic legibility claim, new dependency or backend change.

Analyze and validate: derive negative tests independently for stalled loading, timeout/abort cleanup and white/transparent output, plus positive normal text/scanned-image cases at desktop/phone widths. Record exact-head commands/results, skipped checks and remaining limits in convergence/PR metadata. Implementation, review, validation and owner acceptance remain separate; this plan records no new test pass.
