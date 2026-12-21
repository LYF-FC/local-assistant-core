# Convergence: spec 119

Base `13d61ad6e8c16aa70f6878c9812a1470613628a0`; design commit `4ba59dd499e9139fa46500239aef122eedddf39c`; this document describes the implementation commits on top of the design commit (see `git log`).

## What is implemented (source engineering on the branch; not merged, accepted or deployed)

- Migration `0055_filing_opaque_original` (owner-approved per the implementation brief): replaces `butler_seal_filing()` with the `0039` body plus one OR branch in the INSERT rule; refuse-on-downgrade; no table, column, role or grant. **Not run against PostgreSQL.**
- `POST /api/v1/filing/request-original` (`filing.request_original`): owner/scope authority, exact revision, folder environment and mode, eligibility (`encrypted`, active, unreviewed, digest and size), exact consent, purpose mismatch, replay of a live request, activation epoch, destination taken, request cap of three per document revision. Derived destination `invoices/originals/<document id>.pdf`. Distinct sealed purpose (`family-alpha-opaque-v1` / `opaque-original`) in the existing `folder_consent` column.
- Worker: `inspect_original` for an original row (no plan consulted); the existing claim, publication, intent, no-overwrite publish, receipt, audit, replay and reconcile code runs unchanged. `consent_authorizes` judges an original row by the original record only and any other row by the invoice record only.
- `documents.py`: forgetting a document also scrubs its filings (needed because an original has no invoice review through which the invoice path scrubbed them).
- Frontend: `OriginalFilingPanel` ("File original", two acknowledgements, receipt, history, cancel of an unstarted request) mounted for an owned `encrypted` document; `requestOriginal` client; wording.
- Workflow wiring: the mocked browser spec is in the hosted-CI step for the mocked specs; the real-stack spec is in the PDF-worker phase of `scripts/test-containers.sh`.
- `backend/tests/mvp_leakage_inventory.py` classifies the new route (credited to the owner/scope test); `docs/LOCAL_FOLDER_PILOT.md` has an operator section; head references moved to `0055` in the tests and `scripts/test-db-restore.sh` that name the current head.

## Checks of the documents against each other

Read through by the author after the code was written: `spec.md` behaviour, `plan.md` steps and `tasks.md` items name the same route, purpose, derived path, checks, files and migration; the first design text differed in four places (request cap and revision, replay rule, forgetting, order of refusals) and was corrected in `spec.md` "Implementation notes". No tool checked this. Spec Kit steps were done by hand; no step was skipped, but the spec, plan and tasks were first written as a design before the code and updated after it.

## Tests, by level

Ran, passed:
- In-process (SQLite) `backend/tests/test_filing_original.py` (57 tests): journey byte-for-byte with the parser forbidden; intent before effect; invoice journey and invoice route unchanged; consent mismatch and malformed consent; no shortcut or metadata field; eligibility by status, review and forgetting; wrong owner/scope, environment and mode, unactivated root; other-purpose row blocks; neither digest authorizes the other purpose; source no longer restricted withdraws; replay, retry after unknown, collision, bytes changed, request limit; revoked/reactivated and restored-epoch authority with a fresh request; wrong root; forgetting scrubs; migration text (restores `0039` exactly, adds no grant).
- Frontend vitest `original-filing-api.test.ts` (request body, refusals, response checks, wording); full vitest suite and `tsc -b` pass.
- `make policy` (repository checks, CI scope tests, script tests) passed.
- `ruff check` and `ruff format --check` pass.

Written, **not run** (browser and PostgreSQL tests do not run in the authoring environment; a skip would not be evidence):
- Mocked browser spec `frontend/browser/original-filing.spec.ts`; real-stack spec `frontend/e2e/original-filing.spec.ts` (negative case only).
- PostgreSQL module `backend/tests/integration/test_filing_original_postgres.py` (fresh-database `ws` fixture only): seal accepts/refuses, runtime role, no delete, downgrade refusal and round trip, `alembic check`, no new grant, revoked/restored authority, wrong root, collision, retry, cross-purpose row refused by the worker.

`make check` was run and the backend step **failed** in this environment: the remaining failures are in `test_recovery_set_*`, `test_recovery_staging` and `test_calendar_fetch` (subprocess-based tests whose child process fails or differs on this macOS host, e.g. `__CF_USER_TEXT_ENCODING` in the inherited environment). Three failures in `test_mvp_leakage_inventory.py` were caused by this slice (unclassified route) and are fixed. Whether the recovery failures also occur on the base head is stated in the handoff, not here.

## Remains

- Run the PostgreSQL module and the migration round trip on a disposable database; run both browser specs.
- A5: recorded Mini browser case with a synthetic restricted PDF that the real worker reports as `encrypted`, and the PostgreSQL negative cases (consent, cross-purpose replay, stale/revoked/restore authority, wrong owner/root, collision, retry). A4: independent review of the exact head.
- A6: gate, register and derived views are updated in that step (a first version was written in the repair of task `t_f85c35c9`, below). A1: PR review and merge; then separately the private owner-authorized walkthrough with the actual PDF and verification of the unchanged original, the matching filed copy and the durable receipt. Owner acceptance is separate and is not claimed. The open questions in `spec.md` remain open.

## Repair of the browser harness and gate records (task `t_f85c35c9`)

Starting head `87413260241013dcfa1724c807381f8fb456cc72`. No runtime code, migration or test of the earlier slice was changed.

### Implemented

- Positive real-stack harness: `scripts/original-filing-browser/run.sh` (with `make_fixture.py`, `seed.py`, `verify_report.py`) and `frontend/family-alpha/original-filing.spec.ts` with `original-filing.config.ts`. It follows the Spec 117 convention (a script-owned disposable Compose project, a Node 26 browser container, recordings in the private run folder, a JSON report checked for zero skips with video and trace) and reuses that harness's Dockerfile, pinned networks and `check_stack.py`. What it asserts is listed in `spec.md` ("Positive real-stack harness"): the real worker's `encrypted` answer from the upload, refusals that record nothing, the actual "File original" button and a 201 from `POST /api/v1/filing/request-original` carrying exactly the shown body, the real folder worker's receipt, one byte-identical file at the derived path, the stored original unchanged, a replay with the same inode, a stop and start of the whole stack, a second recorded case after it, the single durable `filed` row and the audit events.
- Gate 7 entry in `PROJECT_MASTER.md` (candidate status kept; merge and acceptance facts of other specs untouched), the DOC-03 register row, the decision record for migration `0055` in `DECISIONS.md` (from the approval quoted in `spec.md`; the approval date is not in the Spec 119 documents and is not stated), the register fingerprint in `docs/FEATURE_PROGRESS.json`, and the derived views, regenerated with `python3 scripts/build_feature_overview.py`.
- An operator note in `docs/LOCAL_FOLDER_PILOT.md`.

### Tested, by level

- Ran: `make_fixture.py` produced the fixture (it checks for `%PDF-` and `/Encrypt` itself); `python3 scripts/build_feature_overview.py` verified the regenerated views; `git diff --check` was clean.
- **Not run**: the harness itself (no Docker was available to the author), therefore neither browser case, no recording, no host check, no restart, no database or audit check. The spec file and the shell script were not type-checked or executed here (the tool calls were not permitted); they were read through against the Spec 117 originals. The mocked spec, the PostgreSQL module and the earlier real-stack negative spec are also still not run.
- The fixture is the repository's existing synthetic restricted file; that it is of the "opens without a password" kind was not verified (no poppler available).

### Remains

- Run the exact command on the Mini and report its output: `bash scripts/original-filing-browser/run.sh --destination <new empty unsynced directory outside the repository> --expect-head <head>` (A5 with Muse). Until that output exists nothing about the positive case is claimed.
- The case is not a hosted-CI step (spec.md, open question 7).
- Everything listed under "Remains" above is unchanged.

## Hosted browser fixture fix (PR #166, run 50747155469)

Starting head `5322829`. All five `frontend/browser/original-filing.spec.ts` tests timed out on the first locator for "Synthetic restricted PDF". Cause found by reading, not by running: `parseDocument` (`frontend/src/documents-api.ts`) requires a 64-hex `text_sha256` on every `pdf_text` document, and the test row omitted it, so the page rejected the list response and never showed the button. The `ready` case also sent empty content and zero lines against a one-line page span, which the parsers reject.

Changed (test file only, no production code): the fixture row now carries `text_sha256` (SHA-256 of the empty string for the copy-restricted case, as `backend/app/documents.py` computes it from `content_text`; a 64-hex placeholder for `ready`, like the other browser fixtures) and, for `ready` only, `content_text: "synthetic"` and `line_count: 1`.

Not run: the five Playwright cases (no `npx` in this sandbox). Run: `cd frontend && npx playwright test browser/original-filing.spec.ts` (or `bash scripts/test-ci-browser.sh original-filing.spec.ts`); expect 5 passed, 0 skipped. Nothing about their passing is claimed.

## Hosted PDF-phase sign-in isolation (PR #166, run 50752146928, task `t_4080c8c4`)

Starting head `f4afe31`. Cause (from reading the code and the A1 diagnosis; the CI log file named in the brief was not in this worktree and was not read): the account limit in `backend/app/identity.py` (5 per account per 15 minutes) was exhausted on `browser-documents-owner`, which this spec's real-stack file shared with `pdf-ingestion.spec.ts` (2 + 5 sign-ins; the filing file runs first alphabetically).

Changed (test harness only): `scripts/browser-fixtures.py` seeds `browser-documents-filing`; `frontend/e2e/original-filing.spec.ts` signs in as it. Authentication, throttling, authorization, coverage and product code are unchanged; no retry added.

Tested: `make check` (see handoff). **Not run**: the containers phase and Playwright (no Docker here). Expected evidence: `pdf-ingestion.spec.ts` all passed and `original-filing.spec.ts` 2 passed in the PDF phase. Remaining risk: `browser-documents-owner` is exactly at its limit of 5 in `pdf-ingestion.spec.ts`; a sixth owner sign-in there would need its own account.
