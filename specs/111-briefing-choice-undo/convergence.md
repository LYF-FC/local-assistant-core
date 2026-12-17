# Convergence: spec 111

Written after the implementation. It records what exists, what was tested at which level, and what remains. Nothing here is an acceptance.

## Implemented (branch `codex/muse-spec111-durable`, on `main` at `0ec5eef`)

- Migration `backend/alembic/versions/0052_needs_choice_undo.py`: `ck_needs_candidate_choice` also permits `state IS NULL AND snoozed_until IS NULL`. The downgrade refuses (a `DO` block raises) while such a row exists; otherwise it restores the earlier constraint. The model's constraint matches. No grant, role, table or column changed (`runtime_role.py` untouched). The migration and the downgrade rule await owner approval, as the spec says.
- `app/needs.py`: `undo()` (row lock, the same hiding rule the briefing uses, UPDATE of the existing row, `needs.undone` audit in the same transaction, idempotent `changed: false` replay, 409 otherwise, audited as a denial under the existing `needs.not_found`) and `choices()` (own active hiding rows, at most 100, filtered by `eligible()`). Routes `POST /api/v1/needs/undo` and `/choices`.
- Calendar permanent Dismiss: unchanged and still refused (422); no control added.
- Frontend: strict `parseNeedChoices`, `listNeedChoices`, `undoNeed` in `calendars-api.ts`; a "Hidden by you" section with Undo in `NeedsCandidates.tsx` (both briefing views use it); `choiceText` in `daily-overview.ts`.
- Head references moved to 0052 in `test_calendar_schema.py`, `test_recovery_staging_postgres.py` and `scripts/test-db-restore.sh` (the restore script was edited but not run).
- The route inventory in `tests/mvp_leakage_inventory.py` credits the two new routes.
- `docs/CALENDARS.md` and `DECISIONS.md` describe the behaviour and the owner decision with its open points.

## Tested

| Level | What | Result |
|---|---|---|
| SQLite unit (backend) | `test_needs_candidate_controls.py`, `test_calendar_derived_needs.py`: undo of snooze and dismissal; neutral and unconfirmed afterwards; replay leaves one row and one `needs.undone`; confirmation, elapsed snooze, stored calendar dismissal and missing row give 409; second viewer and revoked viewer refused; bad CSRF and no session refused; audit failure leaves the row unchanged (503, no success); list bounded and drops a forgotten record; calendar Dismiss still 422 | passed locally |
| Frontend unit | parser refuses unknown rule, source type, choice, extra fields, duplicates and more than 100 items; undo request and reply shape (`calendars-api.test.ts`); typecheck and production build | passed locally (`make frontend`) |
| Lint, format, repository policy | `ruff check`, `ruff format --check`, `make policy` | passed locally |
| PostgreSQL | written, **not run**: `test_needs_candidate_states_postgres.py::test_0052_upgrade_downgrade_and_audit_survival` (moved there from `test_migrations.py` in the correction addendum; old rows, refused downgrade with a neutral row and nothing changed, downgrade after removing it, re-upgrade, audit rows retained); `test_needs_candidate_states_postgres.py` (neutral pair only, other combinations refused, runtime DELETE and TRUNCATE denied, competing undo requests through separate connections in the `ws` fresh database give one neutral row and one success event) | not run here |
| Browser | written, **not run**: new test in `frontend/e2e/calendars.spec.ts` (two synthetic viewers, undo of a dismissal and a snooze, reload, calendar Dismiss never offered, phone-width check and screenshot). `scripts/test-containers.sh` already runs `calendars.spec.ts` with `BUTLER_CALENDAR_BROWSER_TESTS=1`, so hosted CI runs it. No Playwright video or trace recording was made | not run here |

## Not run, and a local failure to note

- `make check` did not finish green in this macOS sandbox: the backend run reported failures and errors in `test_recovery_set_*`, `test_recovery_staging.py` and one `test_calendar_fetch.py` test. They are outside this change; the handoff states whether they were also reproduced on the base commit.
- No PostgreSQL, container, browser, `scripts/test-db-restore.sh`, restart or host check was run.

## Remains

- Owner approval of the migration text, the neutral-pair constraint and the refusing downgrade, and answers to the other open questions in `spec.md`.
- Disposable PostgreSQL and hosted browser runs, then independent review; Playwright videos and traces for desktop and phone as the A5 plan asks.
- Owner gate acceptance and any real connector authority stay separate and are not claimed.
- Status records, the master and the register are updated in the A6 step.

## Evidence addendum, 17 December 2026

This addendum supersedes the "Not run" statements above where it differs; the earlier text is kept as the record of the implementation step. It concerns the old exact candidate `8e56cac` only (full hash `8e56cace2ad5ae30f29c958faa82800490fa69f8`), not any later commit.

- A5 ran the full local harness outside Git at `8e56cac`: `failures=0`. Steps that passed: ruff check and format, repository policy, CI scope tests, backend unit tests, frontend, owner rehearsal script tests, cobrain tests, readiness tests, and the PostgreSQL integration suite in a disposable container. So the PostgreSQL tests listed above were run in that harness, and the "not run here" cell for PostgreSQL is out of date for that candidate.
- The backend unit step reported 51 failed, 3102 passed, 652 errors, which the local harness allows as the known Mac baseline. These failures were not compared against a base checkout, so this does not show they are unrelated to this change.
- Still not run: hosted CI, browser execution (the test is switched on in `scripts/test-containers.sh`; no browser has run it), `scripts/test-db-restore.sh`, and independent review. The first integrator review of `8e56cac` gave verdict FIX for documentation only; its code reading found no blocking issue, and it ran no tests.
- Later commits, including this addendum, have no exact-head evidence yet. Evidence for them is not claimed here.
- Owner confirmation of the migration text, the neutral-pair constraint and the refusing downgrade remains open.

## Correction addendum: isolated migration test and wording (A4 review of `f4f5b6d`)

- **Sealed audit row.** `test_migrations.py` no longer inserts a `needs.undone` audit row or neutral rows into the shared migrated database. The same coverage (exact 0052 upgrade, old confirm, snooze and dismiss rows, refusing downgrade with nothing changed, audit survival, downgrade after the neutral row is removed, refused neutral insert at 0051, re-upgrade with rows and audit kept) is now `test_0052_upgrade_downgrade_and_audit_survival` in `test_needs_candidate_states_postgres.py`, in the fresh-database `ws` fixture whose teardown drops the database. No trigger, grant or runtime code changed. Level: PostgreSQL, written, **not run here** (both files skip without the disposable database); only lint, format and a collection run (14 skipped) were done on them.
- **Unit tests on a Mac.** `uv run --locked pytest tests/test_needs_candidate_controls.py tests/test_calendar_derived_needs.py --allow-unix-socket`: 50 passed. The same command without `--allow-unix-socket` ends in setup errors from the pytest-socket block (25 errors in `test_needs_candidate_controls.py`), so the harness's allowance of known Mac failures says nothing about these tests; the targeted run above is the evidence.
- **Approval wording.** `DECISIONS.md` and `spec.md` now say the owner approved the migration and `needs.undone` in principle; the exact SQL, constraint and downgrade rule are implementation choices awaiting review.
- **`needs.nothing_to_undo`.** It is a newly recorded event type at the base commit and is not named in the owner decision. Recorded as spec.md open question 5 with the recommendation to reuse the existing `needs.not_found` denial name; this was superseded by the addendum below, which reuses `needs.not_found`.
- **Still not run:** PostgreSQL (including the moved test), browser, hosted CI, `scripts/test-db-restore.sh`, independent review of this correction.
- **Remains for the A6 step:** `PROJECT_MASTER.md` still links to the old `DECISIONS.md` heading anchor and still says `0052` is "approved"; both are updated in the A6 step.

## Correction addendum: undo denial stays in the existing audit taxonomy

- **Change.** The 409 refusal (confirmation, elapsed snooze, stored calendar-rule dismissal, no row) is now audited as a `denied` row under the existing `needs.not_found` event instead of a new `needs.nothing_to_undo`. The only new event type is `needs.undone`. Response status and body, audit-before-response, permission checks, idempotent `changed: false` success and the single `needs.undone` event are unchanged. No migration or grant changed; the isolated PostgreSQL test is kept as is.
- **Docs.** spec.md (open question 5 settled inside the slice, owner not asked), plan.md, tasks.md, `docs/CALENDARS.md` and `DECISIONS.md` updated; the `PROJECT_MASTER.md` link to the DECISIONS heading was corrected and its wording now separates what was approved in principle (migration `0052`, `needs.undone`) from reviewed implementation details (exact SQL, neutral-pair constraint, refusing downgrade), which still await owner confirmation.
- **Tested.** Narrow unit tests, `uv run --locked pytest tests/test_needs_candidate_controls.py tests/test_calendar_derived_needs.py --allow-unix-socket`: 50 passed (the refusal test now asserts four `needs.not_found` denials). **Not run:** PostgreSQL, browser, hosted CI, independent review of this correction.

## Owner migration decision and exact-candidate evidence, 17 December 2026

The owner approved both the neutral-row constraint and refusal to downgrade while neutral rows exist, as tested on `4c8d96c3eb58cdeee482faa193d0e66beefb280d` in [PR #154](https://github.com/LYF-FC/local-assistant-core/pull/154). This resolves the migration approval statements above. The earlier passages retain the status at the time they were written.

At that candidate A5's local full harness passed with disposable PostgreSQL and the documented Mac baseline allowance. The isolated Mini undo Playwright case passed with video and trace retained, A4 confirmed this candidate, and [Foundation CI 49980346683](https://github.com/LYF-FC/local-assistant-core/actions/runs/49980346683) passed all six checks. The approval update changes documentation. Integration and owner acceptance remain pending.
