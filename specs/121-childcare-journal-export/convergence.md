# Convergence — parent-only journal export (Spec 121 S1)

Synthetic data only. Read with [spec.md](spec.md), [plan.md](plan.md) and [tasks.md](tasks.md).

## Honest note on order

The first draft of the service and route code was written before spec.md, plan.md and tasks.md were put on disk; those three were written afterwards and then read against the code and tests. They are not a prior design that the code was held to. Tests, frontend and browser case were written after the three documents were drafted.

## Status

Implemented on branch `work/gamma-care-export/a3-parent-export`. Not merged, not deployed, not accepted by the owner. The project and register records are updated in the A6 step.

## Cross-check of spec, plan, tasks and code

Read against each other after the code was written: R1 (route, body, 422 on extra fields), R2 (gate, lock, audit before release), R3 (file content), R4 (button, client), R5 (inventory and matrix), R6 (no migration, grant or delete) each map to code or a test below. One difference found and fixed while writing: the first test for "any time" advanced the clock seven hours, which expired the synthetic sessions (403, not an export); it now advances 20 minutes. Spec open questions are unchanged by the code.

## What is implemented

| Task | Result |
|---|---|
| 2.1 | `export_journal`, `export_bytes` in `app/care_journal.py`. |
| 2.2 | `POST /api/v1/care/export` in `app/care_routes.py` (attachment, `no-store`, `nosniff`). |
| 2.3 | Route inventory entry (`mvp_leakage_inventory.py`) and matrix wording/`OUTSIDE` entry (`test_history_portability_matrix.py`). |
| 3.1 | `tests/test_care_export.py`, 14 tests. |
| 3.2 | `tests/integration/test_care_export_postgres.py`, 2 tests. |
| 4.1–4.2 | `exportJournal` in `care-api.ts`; "Export journal" button in `CarePanel.tsx`. |
| 4.3 | New case in `e2e/care-journal.spec.ts`; `scripts/care-browser-fixtures.py check` also requires a `care.journal_exported` audit row and the absence of the unsaved-draft marker from audit text. `scripts/test-containers.sh` already runs the whole `care-journal.spec.ts` in its fresh-stack phase, so no change to it was needed and the new case runs on hosted CI. |

No migration, no change to `app/runtime_role.py`, no grant, no delete, no change to operator functions.

## What was tested, at which level

Run here, passing at the time of writing:

- SQLite route tests through the real app and login (`tests/test_care_export.py`, 14 tests): refused for scope-holder without membership, member of another journal, household, administrator; no session, missing or wrong CSRF, foreign Origin; another or unknown journal; revoked member with a live session; scope removal; file equals the timeline, the history route and the receipts; no draft text and no payload digest; byte-identical output across parents and time; headers; audit row holds counts and a digest only; failed audit write returns 503 and no file; nothing stored by an export; extra body field is a 422.
- Together with the care route tests, the route inventory and the history/portability matrix tests (159 passed in one selection run).
- Frontend: `npm test` (56 files, 1511 tests, including two new export client tests), `npm run typecheck`, `npm run build`.
- `ruff check`, `ruff format --check`.

`make check` did **not** pass here. Its backend step finished with 51 failed, 4308 passed, 652 errors (10 min). Every failure is in `tests/test_recovery_set_*.py`, `tests/test_recovery_staging.py` (errors in their own fixtures) and one in `tests/test_calendar_fetch.py`; the foundation convergence recorded the same recovery-staging fixture errors and the macOS-only `__CF_USER_TEXT_ENCODING` calendar failure. None involves the care code, but this was not compared against the base commit, so "environmental" is an assumption, not a finding. Because make stops at the backend step, the frontend and policy steps were run separately: `npm test`, `npm run typecheck`, `npm run build` and `make policy` all pass. No care test, route inventory or matrix test failed. A first `make check` attempt was killed by the 10-minute background limit at 93% with no failures shown.

**Not run here:**

- `tests/integration/test_care_export_postgres.py` (PostgreSQL: runtime role cannot delete, digest in the real audit table, revocation committed first beats a waiting export). Written without a local PostgreSQL; unproven until hosted CI or a disposable stack runs it.
- The new browser case in `e2e/care-journal.spec.ts` and the extended fixture `check`: the browser stack is not available here (Playwright refuses outside the disposable test environment). Switched on through the existing fresh-stack phase, but never executed, and not even listed by Playwright here.
- The new test relies on earlier cases in the same file having created entries (it expects at least one); run alone on a fresh stack it would fail on that assertion.
- Restore, backup and recovery behaviour of exported data: not touched.

## What remains

1. Run the PostgreSQL and browser tests on hosted CI or a disposable stack.
2. Owner answers on the open questions in spec.md (display names and voided entries in the file, retention of the downloaded copy, size limits).
3. S2 (full erase) and S3 (recovery guard) of the planner's Q5 plan: not built; they need the owner's decisions on the erase mechanism, the marker location and the runbook.
4. Records in the authoritative documents are updated in the A6 step.
