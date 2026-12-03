# Spec 078 convergence record (24 November 2026)

Engineering evidence gathered on the branch `work/mvp01-paper-invoice/a3-implementation`, base `origin/main` `22420be8f9d7799e82aa8d38e88a1314dbc303d9`, before it was merged. Implementation, integration, testing, verification and acceptance are separate. **Integration:** merged via PR #89 (merge `b3df1b6b0d905f03ad884971efc3ecf2684a3a24`, PR head `33a5acbe4f0a3e52910a88ea13402263a9770495`, 29 November 2026). **Verification:** none. **Acceptance:** none. The merge is not a recorded owner decision on `pdfjs-dist` (A-4). Nothing here is CI evidence. Every live observation was made on a **disposable patched copy** of the rehearsal (project `local-assistant-core-mvp01-verify`, ports 18091/18454, subnet 172.29.245.0/28, torn down afterwards); the owner's stack and project were never started, touched or reset.

## Results (author's Mac, Darwin, Docker 29.9.3; synthetic only)

| Check | Result |
|---|---|
| Backend ruff check / format check (incl. `pdf-worker`) | pass |
| `make frontend` (`npm ci --ignore-scripts`, `npm test`, build) | 861 tests pass; build ok (the pdf.js worker is a separate 1.3 MB lazy asset; the main bundle is unchanged) |
| `make policy`: `check_repository.py`, `test_ci_scope.py`, `scripts/test_mvp01_owner.py` | pass; 23 script tests (new: overlay in every compose call, `pdf_worker` in both restart modes, stop/start/flag persistence/rollback/idempotence/refusals, fixture determinism + published checksums + size limit + unique ids, checksum mismatch refusal) |
| `build_feature_overview.py --check` | pass (the register is untouched) |
| Disposable PostgreSQL 17 (own container, `BUTLER_ENV=test`): `test_mvp01_paper_invoice_postgres.py` | 3 passed: every unavailable attempt adds a version and resets review (D7 regression, original kept); injected OCR result with a plausible wrong total, owner correction/Unknown (no live OCR text asserted); non-owner reader may read the original but has no change controls; a peer gets 403/404 for every operation; stale revision 409, invalid mode 422, unknown id 404 |
| Live (patched copy), real Poppler/Tesseract: `paper-journey` | 34 checks pass: text PDF `ready` (text engine, 1 page); scan `no_text` → explicit OCR `ready` (OCR engine, review reset, new version); both reviewed with Unknown fields kept Unknown, plan approved without effect, one exact request each, both **Filed** once with history requested/attempted/filed |
| Live: `restart --kill` (list now includes `pdf_worker`), then `paper-verify` | `docker events`: `kill signal=9` and `die exitCode=137` for `pdf_worker` (and the other four); same documents, extraction states, reviews, one Filed request each, ledger effects unchanged |
| Live: `pdf-worker stop`, `restart --kill`, `status`, `paper-worker-down`, `pdf-worker start`, `paper-repaired` | the worker stays stopped across the kill-restart and `status` says so; with it stopped the import succeeds, extraction is `unavailable`, the original is kept byte for byte, text cannot be attested as reviewed, each attempt adds a version; after the start, Re-extract is `ready` and unreviewed |
| Live: `paper-peer` (the synthetic peer's password replaced on the disposable copy only) | 23 checks: documents list/read/original/extract refused in both owner scopes; nothing of the owner in the peer's own scope |
| Live browser (Linux Playwright 1.65.1, public CA only, no TLS bypass), `mvp01-paper.spec.ts` phase `paper-ui`: badges per state; original drawn as canvases for the text PDF and the scan (non-blank), no `iframe/embed/object`; OCR wording; *Unknown is not zero* on plan and filing view; 390 px without horizontal scroll; **hostile PDF (OpenAction JavaScript, page action, URI link to `example.invalid`): no dialog, no popup, no navigation, no request to an external host** | 2 passed |
| Same, phase `paper-down` (worker stopped): badge, offline wording, original kept, buttons locked until the owner confirms, original still viewable, 390 px | 1 passed |
| Regression on the same copy with the overlay: spec 076 `journey` (34 checks) + `verify` | pass |
| Regression: spec 077 `outage on`, `outage-journey`, `restart --kill`, `peer`, `outage off`, `outage-end` | all pass; ledger effects 3 → 4 (+1); the filing resolved within the checker's first minute, so the 15-minute bound was not exercised |
| Repo confinement probe `scripts/pdf-worker-checks.py` in a disposable container of the rehearsal's PDF worker image (id `0502cd08f744`) | passed (syscall/CPU/memory/output limits and the synthetic PDF states). This supports "the repo's own probe passed on this image", not verified confinement of the owner stack |

## Findings made while implementing (fixed or stated)

- nginx serves `.mjs` as `application/octet-stream` with `nosniff`, so a `?url` pdf.js module worker was blocked; the worker is now bundled as a classic same-origin script (`?worker`) and the CSP is untouched.
- The first scan fixture was 1.3 MB (noise defeats compression) against the 128 KiB original limit; it is now 22 KB at 100 dpi without noise. On this setup OCR dropped the blurred Total line (status still `ready`) and read the invoice number with a space (`MVP 01-…`); both are recorded as observed once and never asserted.
- The `scripts/` CI container image of Playwright must match the package (1.65.1); the sign-in limiter (5 per 15 minutes, never cleared) forced waiting between browser runs on the disposable copy.

## Re-run on the shipped code (A1 conditions, 24 November 2026)

After the page cap (3), the acknowledgement gate and the "not verified confinement" wording, a **fresh** disposable copy (same ports/subnet/project name pattern, torn down afterwards) was started from this working tree: `paper-journey` (34 checks), `paper-hostile-import` (the hostile, a damaged and an oversized-page test PDF imported as ordinary documents), Playwright `paper-ui` (3 passed: badges/original/wording/Unknown/390 px; hostile PDF with no dialog, popup, external request or embedded PDF; **damaged and 100000x100000-point PDFs end in the visible "could not be shown" state or a bounded canvas of at most 4 million pixels, no crash**), then `pdf-worker stop`, `paper-worker-down` and Playwright `paper-down` (1 passed). The browser phases ran with the view button locked until the acknowledgement was ticked. Not re-run in this pass: SIGKILL/peer/076/077 regressions (done earlier on the previous working tree; the later changes touch only the frontend view, one test file and the checker's agent-only import).

## Review round (A4 findings F1-F6, 24 November 2026)

Fixed in one batch: the drawn original and the "worker is back" confirmation are cleared whenever the open document or its revision changes (e2e case: view A, open B, no stale render, box unticked; and the box unticks after switching away and back); the viewer now owns a `PDFWorker` and a loading task that are cancelled/terminated on Hide, another document, unmount, a 20-second limit and after the last page (unit tests with a fake pdf.js: Hide mid-render, timeout, aborted signal, 3-page cap, very tall/narrow/non-finite pages refused); the scan PDF embeds one committed compressed stream byte for byte (`invoice-scan.pixels.zlib`), so no platform's zlib can change the fixture; wording nits; the stopped flag is also tested across `start` and `rebuild`; the pdf.js choice is listed as an **unconfirmed engineering choice** in the spec and the master.

Finding: `disableFontFace: true` (a requested hardening) renders the non-embedded standard fonts of the text PDF as a **blank page** (observed in the browser); it is therefore left at the default and the alternative (bundling pdf.js's standard font files) is an open follow-up. `useSystemFonts` stays at its default.

Browser evidence on the final code (a fresh disposable copy, torn down): `paper-journey` 34 checks; Playwright `paper-ui` 4 passed (badges/original/wording/Unknown; hostile PDF; stale-view case; damaged and oversized-page PDFs) and `paper-down` 1 passed (with the confirmation case). Local: ruff, repo policy, overview check, test_ci_scope, 24 script tests, `npm ci` + 867 vitest + `tsc -b` + build. Earlier `tsc --noEmit` runs in this record did not check the app (the build's `tsc -b` does); the claims above rely on `tsc -b`.

## CI failure round (run on `bcfebc2`, 24 November 2026)

Two existing e2e tests (`pdf-ingestion.spec.ts`) failed because the new extraction explanation used `role="status"` (a second status in the Documents region) and replaced the sentence "OCR recognition is uncertain": the explanation is a plain paragraph again and the old sentence leads the OCR wording. The existing frontend e2e files were then run against disposable copies of the CI phases (own project name, ports and subnet; a Linux Playwright 1.65.1 container, public CA only; torn down afterwards): `documents.spec.ts` 13 passed; `pdf-ingestion.spec.ts` 5 passed (PDF worker phase with the repo's own `pdf-worker-cases.py`); the answers phase (`answers`, `calendars`, `routines`, `invoices`, `emails`, `installation`) 36 passed; `document-archive.spec.ts` 3 passed; `inbox.spec.ts` 4 passed plus the approvals-untouched check; default-phase specs `capture`, `context`, `discovery-review`, `discovery`, `auth` (21 of 22 passed), `memory`, `reminders`, `tasks`, `work` 25 passed. **`auth.spec.ts:45` could not run in this harness** (it calls `docker compose exec` from the test, which a containerised runner does not have; the file is unrelated to this change). **Not run:** the Work-notes phase (`work-notes`, `work-debrief`, `work-export`, `work-meeting`, `work-review`: unrelated panels, separate fixtures), `local real UI` variants, and the fixed 30-login budget behaviour of one default run (the specs were run in fresh batches, so the CI default run's shape was not reproduced).

The failing PostgreSQL test of that run (`test_work_source_withdrawal_postgres.py::test_exact_note_and_effect_capacity_is_complete`, `LockNotAvailable`) passed alone three times on this branch and once on main `22420be`, and the **whole** integration suite (1216 tests incl. the three new ones) passed on a fresh disposable PostgreSQL 17 database with this working tree. That is evidence for a flake, not a proof; the exact-head CI run is the evidence that counts.

## Fix round after the A5 verification (25 November 2026)

F-A5-1: the hostile test PDF had an unbalanced JavaScript string (the catalog was malformed, pdf.js refused it, and the e2e case passed on the "could not be shown" branch). The parentheses are now escaped; the same case now requires the page to be **drawn** (non-blank), clicks the link area and asserts 0 dialogs, 0 popups, 0 requests outside the origin (including `example.invalid`), no iframe/embed/object and an unchanged URL. The damaged-PDF case keeps the "could not be shown" branch. A4 residual 2: the worker thread, PDFWorker and loading task are created inside the `try`, so a synchronous failure still tears down (unit-tested). A4 residual 1: `stop()` waits at most 500 ms for the loading task's own destroy before terminating the thread. **Not shown to help:** a probe of `document.fonts.size` in the browser read 0 both while a page was shown and after 20 view/hide cycles, so it cannot measure the leftover A5 saw; whether the bounded wait stops the accumulation is unverified and stays a known limit (reload the page after many views, as the rehearsal guide now says).

Fresh disposable copy (torn down): `paper-journey` 35 checks, `paper-hostile-import`, Playwright `paper-ui` 4 passed (incl. the drawn hostile case) and `paper-down` 1 passed after `pdf-worker stop` and `paper-worker-down`. Local: `npm test` 870, `tsc -b`, build, `check_repository.py`, overview check, 24 script tests.

## Import list refresh (29 November 2026, unmerged branch from `main` `2f69230`)

Defect (reproduced twice, reported through the coordinator from the owner's testing): after a successful `EmailImportPanel` import the `DocumentsPanel` list stayed stale until Reload or a source save. Fix: the import panel signals a completed intake (imported or replayed) and the panel re-reads the current list with its own abort controller, so the import result and duplicate notice stay, opening the imported document does not cancel the re-read, and a scope, search, reviewed-only change or unmount drops it. A refresh answered 401/403/404/410 clears the library as other reads do; any other failure keeps the old list and says it may be out of date. The page cursor is kept, so on a later page a new document may not be visible there.

Evidence: `frontend/browser/documents-import.spec.ts` (mocked API, harness `test-harness/documents.html`), 6 cases at first: all failed before the fix and passed after it. A review round added 11 cases (17 in all): a read refused with 403, 404 or 410 while the re-read is in flight (these three and the alert case below failed before their fix: a refused read cleared the library but the late list answer put it back, now aborted wherever the library is cleared), a re-read refused with those statuses, opening the imported document not cancelling the re-read, unmount aborting it, the page cursor being kept, a later successful re-read removing its own "could not be refreshed" alert, and an unrelated error staying. 17 passed.

Two observations from the agent macOS browser run on `33a5acb` (not an owner acceptance) were then fixed on the same branch. After Run OCR or Re-extract the list kept the old extraction badge until a reload: the list is now re-read after either. The "Document saved…" notice after a source save was wiped by the library reload that follows it: it is now kept until the next action. Three more cases failed without the fix and pass with it (22 in this file, with the two forget cases). The notice after Forget document, and the one shown when history reports a forgotten document, were lost the same way and are now kept too, with two cases that failed before.

Run with the Chromium build already cached on the author's Mac (revision 1217, not the one pinned by Playwright 1.65.1) through a temporary config; nothing was downloaded. `npm test` 870 passed, `npm run typecheck` passed. Not run: the stack-based e2e files (including `emails.spec.ts`), any rehearsal stack. The `browser/` tests are not part of CI.

## Oversized pages and R6 (29 November 2026)

R6 says an oversized PDF ends in the visible "could not be shown" state, never a blank. The agent macOS run (Firefox 160.0.1, head `33a5acb`) observed the 100000 x 100000 point test page drawn as a canvas within the pixel budget that was **visually blank**, with no alert: a contract failure. The earlier results above that say a damaged or oversized PDF ends in a visible state or a bounded canvas checked only the pixel budget for that page.

Fix: a page larger than 4000 points on either side is refused before any downscaling (A0, 2384 x 3370 points, fits; a 14400-point bound was proposed first and tightened, because pages that large cannot stay legible), and no page is drawn below 0.5 canvas pixels per point. With the real pdf.js and a mocked API (`browser/documents-original.spec.ts`), A4-size, A0 and 4000 x 4000 point pages with one 14-point line draw dark pixels at 1280 and 390 px widths within the 4-million-pixel budget; 4001 and 100000 point pages show the alert and no canvas. Before the fix, 4 of these 8 failed (the two refusals, and A0 and 4000 points at 390 px drew almost nothing: 20 and 11 dark pixels).

**Open contract gap (not an accepted limitation):** this is a size bound, not blank detection. A page within the bound can still be drawn blank or unreadably small on screen (the canvas is shrunk to the view width), for example very small text on a large page, text of the background colour, content outside the page box, or a font that is not drawn. R6's "never a blank" is therefore not proven for every PDF.

## Restart ordering (29 November 2026)

A plain `scripts/mvp01-owner.sh restart` failed on the owner stack at `2f69230` ("cannot join network namespace of a non running container"): the answer model shares the api container's network namespace and both were restarted together. The model is now stopped first, the other services restarted, and `up --wait` starts it once the api is healthy; `--kill` is unchanged. Script test (fake Docker refusing the combined restart): failed before, passes after. On a disposable copy the fixed restart passed 5 times in a row, with the outage on, with the PDF worker stopped, with `--kill` and from an api-stopped state; the error was reproduced by restarting the model while the api was down, but the old script's `restart` passed 9 times there, so the failure is timing dependent. **Open:** after a Docker Desktop restart the model was seen staying down while the api came back; this change does not alter that (the fixed `restart` recovered it).

## Stack checks for this batch (29 November 2026)

Disposable stack (project `butler-ci3`, own ports and subnet, torn down), images built that day from this source, Linux Playwright 1.65.1 with the public CA only: `emails.spec.ts` 2 passed (now asserts the imported document is listed without a reload), `pdf-ingestion.spec.ts` 5 passed (now asserts the list badge changes from "No text found" to "OCR text (uncertain)" without a reload), `documents.spec.ts` 13 passed. Local: all `browser/` specs 66 passed (cached Chromium 1217), `npm test` 870, typecheck, build, 25 script tests (5 skipped: loopback ports held by a running rehearsal), repository and overview checks. **Not run:** `mvp01-paper.spec.ts` with its new huge-page assertion (needs a fresh rehearsal build; the network was too slow), Firefox, any other e2e file. The statements above that stack-based e2e files were not run refer to the earlier rounds.

A review (A4) found the 4000-point side bound also refused drawable pages (3024 x 4032 photo pages, 612 x 6000 long exports). It is replaced by: width at most 4096 points and area at most 16 million square points (the pixel budget at 0.5 pixel per point). Photo pages either way round, 612 x 6000 and A0 draw dark pixels at 1280 and 390 px; 4001 x 4001 and 100000 points are refused. Re-run: `npm test`, typecheck and `browser/documents-original.spec.ts` only. The 4000-point figures above and the stack runs predate this change.

## Not run / limits

Not run: the full backend unit suite and the full 1200-test PostgreSQL suite (only the new module and the touched script tests), S14 (worker killed mid-request), S16 (duplicate hints), S20 (reset lists compared), S21 (egress/log evidence beyond config), a Linux run of the script tests with free ports (CI), the real-Mac browser pass, a host reboot, clean-host recovery, OCR on a second platform, a 2-page OCR scan, the optional Wi-Fi-off step. The non-owner *editor* is covered by PostgreSQL only (live needs a third fixture user). The pdf.js dependency adds `@napi-rs/canvas` optional native packages to the lockfile (unused in the browser build); it needs the reviewer's explicit look together with the new third-party parser in the browser. The paper-journey checker confirms fields from the document text and falls back to a manual plan when the OCR invoice number is not exact.

## 1 December 2026 — bounded overnight regression follow-up (unmerged)

Branch `work/mvp01-paper-invoice/a1-overnight-regressions` starts from verified main
`4f7bf478fcfe8a44226bdaa4a6529df8293015b7`, with PR #99 head
`fa42a618cdcb2daf88e996425e6c81c30e3a3a21` integrated only locally at
`cca0d0b0b8727f1f9ede454708e3367a15a25ccb`. No GitHub PR merge is implied.

The rendering timer/abort guard now includes loading the PDF engine (not the earlier HTTP original-byte fetch).
After each awaited stage cancellation is rechecked before worker or DOM side effects. Wholly transparent or
near-white output is refused before a canvas is published; prior partial output is removed on failure. Pixel
readback failure and zero-page output also fail visibly. Legitimately blank/faint originals may be refused; the
original remains unchanged and downloadable with the existing acknowledgement. This is not a completeness,
OCR accuracy, displayed legibility or PDF-confinement proof. Dynamic module fetching itself is not cancellable;
late completion cannot create a worker or revive the view.

Exact engineering checks on the final unchanged source files, native Python 3.12.16/Node 22.23.5/Chromium 159:

- Two stalled-engine timeout/abort regressions failed before the fix and passed afterwards.
- The same-turn resolved-render/abort/replacement regression failed before its fix and passed afterwards.
- Frontend unit suite: 877 passed; production TypeScript/Vite build passed.
- Independent A4 review found no remaining blocker in the correction and independently passed all 15
  original-pages unit tests. Reviewed implementation SHA256:
  `e6bc6d407ffa82d3a5dda835624045ea82b906e724be46117563598a7655c111`.
- Independent A5 baseline: 36 browser cases passed before changes. Updated real-pdf.js/synthetic-API matrix:
  47 passed, no skips/retries/flakiness. This includes six blank/white/off-page refusals at desktop/390px,
  a real engine-module timeout (20.306 s), and Hide/switch/unmount checks proving no late worker/view.
- Small text remains an explicit limit: two-point content produced visible backing pixels while displaying
  at approximately 1.046 CSS pixels; large-page baseline 14-point content shrank to about 1–2 CSS pixels.
  These are measurements, not readability acceptance. General R6 legibility and rendering decision A-4 remain open.

The CI container job now runs the document-panel local browser regressions using its already-installed Chromium;
those files were outside the default `e2e/` selection. Hosted CI and a final disposable production-stack journey
for this follow-up remain pending at this source checkpoint. Historical PR #99 run 46412691445 passed all six
jobs at fa42a618; that is not CI for these new changes. Human verification and owner acceptance remain pending.


## Exact merge evidence (3 December 2026)

[PR #99](https://github.com/LYF-FC/local-assistant-core/pull/99) merged at `60769b81c0ccfd947ff6e5bfa5c870feaae45211` from `c85acd3974a08e5bcf252bf76fc9402e4c9200f7`. The Git trees match. [PR-head run 46653065945](https://github.com/LYF-FC/local-assistant-core/actions/runs/46653065945) and [exact-merge run 47172315123](https://github.com/LYF-FC/local-assistant-core/actions/runs/47172315123) passed all six jobs. Individual phase skips do not count as passes. This records integration and testing. The rendering decision, general legibility, personal verification and owner acceptance remain open.
