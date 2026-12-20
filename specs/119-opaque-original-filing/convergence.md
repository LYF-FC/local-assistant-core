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
- A6: gate, register and derived views are updated in that step. A1: PR review and merge; then separately the private owner-authorized walkthrough with the actual PDF and verification of the unchanged original, the matching filed copy and the durable receipt. Owner acceptance is separate and is not claimed. The open questions in `spec.md` remain open.
