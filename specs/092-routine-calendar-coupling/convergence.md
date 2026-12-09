# Spec 092 convergence

Branch engineering on `work/spec092/muse-publish-draft`. Not merged, not verified on a host, not accepted.

## Synthetic walkthrough

Run as automated in-process tests (SQLite), not in a browser:

1. Create a finite daily routine; before the worker runs, `routines` is empty.
2. Run the routine worker once; the briefing lists one `origin: "routine"` item with an open task, and `events` stays empty.
3. Complete, reopen and cancel the task; `task_status` follows each change.
4. Forget the routine; the item disappears and the unreadable count stays zero.

Panel labels, limit notes and the ownership guard are covered by `frontend/src/daily-overview.test.ts`; the rendered panel was not exercised.

Backend cases: `backend/tests/test_routine_briefing.py` (see `tasks.md`). PostgreSQL under the restricted role: `backend/tests/integration/test_routine_briefing_postgres.py`.

## Results

Recorded against the head named in the pull request description, on the merge of `main` after PR #118:

- Hosted CI for that head carries the backend, frontend, containers and PostgreSQL results; it is the evidence for them.
- Local, synthetic: routine briefing, needs candidates, calendar and leakage tests; frontend tests and build; ruff, repository policy and the generated-view check; the PostgreSQL routine and calendar files on a disposable PostgreSQL 17.
- Not run: browser tests (none added); container recovery flows.

## Deviations from the planned wording

- Whether read-only exposure satisfies calendar coupling is left to the owner; no gate status changes.
- Items also carry `owner_id` (for the client guard), `title` and `task_status` (completion lives on the task, not the receipt).
- The leakage inventory is unchanged: no operation was added.
