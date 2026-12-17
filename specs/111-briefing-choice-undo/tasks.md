# Tasks: spec 111

- [x] T1 Migration `0052_needs_choice_undo` with refuse-on-lossy downgrade; model constraint updated.
- [x] T2 `needs.undo` and `needs.choices`; routes `/undo` and `/choices`; route inventory entries.
- [x] T3 SQLite tests: active snooze and supported dismissal undone; confirmation, elapsed snooze, stored calendar dismissal and missing row answer 409; replay leaves one row and one `needs.undone`; second viewer and revoked viewer refused; audit failure rolls back; briefing shows the candidate again; calendar dismiss still 422, including with a stale stored dismissal. Run and passing locally.
- [x] T4 Frontend: parser, API calls, hidden-choices list with Undo, unit tests. Run and passing locally.
- [x] T5 Browser test in `calendars.spec.ts` (two viewers, reload, no calendar Dismiss). Written; not run here; already switched on in `scripts/test-containers.sh`.
- [x] T6 PostgreSQL tests: migration round trip with old rows and audit history, refused downgrade with a neutral row, constraint pairs, runtime DELETE and TRUNCATE denied, competing undo. Written; not run here.
- [x] T6b (A4 MUST) The 0052 lifecycle with a sealed audit row and neutral rows moved out of the shared database in `test_migrations.py` into `test_0052_upgrade_downgrade_and_audit_survival(ws)` in `test_needs_candidate_states_postgres.py`; same coverage kept. Written; not run here (skipped without the disposable database).
- [x] T6c Approval wording in `DECISIONS.md` and `spec.md` reconciled with the slice brief; authority question for the denial event recorded as open question 5.
- [x] T7 Head-revision references to 0052; `docs/CALENDARS.md`; `DECISIONS.md`.
- [x] T8 Check spec, plan and tasks against each other and the code; run the local checks; write `convergence.md`.
- [x] T9 Undo refusal audited under existing `needs.not_found` instead of a new `needs.nothing_to_undo`; one line in `app/needs.py`, one test assertion, docs. Checked with the narrow unit tests (see convergence.md).
