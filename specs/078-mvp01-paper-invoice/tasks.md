# Tasks — spec 078

- [x] T1 compose overlay, kill/restart lists, reset teardown
- [x] T2 `pdf-worker stop|start`, flag persistence, status lines, guide text
- [x] T3 deterministic fixtures P1–P3 and the hostile test PDF generator (agent-only)
- [x] T4 `pdf-extraction.ts` wording, badge, guard, Unknown sentence + tests
- [x] T5 original view with `pdfjs-dist` (pinned, lazy), no embedded PDF
- [x] T6 checker commands `paper-*`
- [x] T7 script tests (overlay, kill list, stop/start/flag/rollback, fixtures, mismatch refusal)
- [x] T8 PostgreSQL tests with injected worker replies
- [x] T9 Playwright spec (paper-ui, paper-down) incl. hostile PDF (N4)
- [x] T10 live run on a disposable copy (see convergence)
- [x] T11 guide, spec records, master entry
- [ ] T12 owner trial (owner only) and acceptance wording (owner only)

## Bounded original-view follow-up (1 December 2026)

- [x] F1 Bound pdf.js engine/module loading and rendering from `renderOriginalPages` invocation to 20 seconds, plus up to 500 ms cleanup; preserve cancellation/stale-output protection.
- [x] F2 Refuse entirely white/transparent rendered output with the visible error state inside existing canvas limits; retain normal text/scan rendering.
- [ ] F3 Independent negative/positive tests, actual pdf.js desktop/phone browser checks, exact-head required checks and a bounded paper-invoice regression; record skips and limits.
- [ ] F4 Reconcile current master/register evidence, fingerprint and generated views; publish final CI evidence in PR metadata without evidence-only pushes.
- [ ] F5 Human verification and owner acceptance (owner only); pdf.js engineering choice A-4 remains unresolved.
