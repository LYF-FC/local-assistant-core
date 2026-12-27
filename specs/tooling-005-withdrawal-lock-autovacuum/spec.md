# Tooling 005 — Source-withdrawal test failed with LockNotAvailable (hosted run 51676672721)

Tooling batch, not a product feature. Source: the slice brief (task t_a977fdf0), released under the owner's standing
delegation; this text does not treat that as owner acceptance. Based on `main` at `423f0ec`. Synthetic data only.

## Observation (as relayed in the slice brief; this worker did not fetch the log)

PR #173 (tooling only, head ca38e87): 1 of 1477 PostgreSQL tests failed,
`test_work_source_checkpoint_postgres.py::test_file_bound_reapply_redacts_current_history_pending_and_commits_both_receipts`,
line 199 (`apply(case, run(case))`), `LockNotAvailable` on `work.draft_revisions`. The statement is
`LOCK TABLE ... IN EXCLUSIVE MODE NOWAIT` in `work_source_withdrawal._begin`.

## Clarifications

- Q: is the cause proven? A: no. Likely, not proven: background autovacuum/analyze holds SHARE UPDATE EXCLUSIVE, which
  conflicts with EXCLUSIVE, so NOWAIT fails at once. The brief says the log does not record autovacuum.
- Q: reproduced? A: no. No PostgreSQL, Docker or `psql` is available on this host. A deterministic stand-in (another
  connection holding SHARE UPDATE EXCLUSIVE) is added as a test, but it was not run here; hosted CI must run it.
- Q: could the test itself have left a connection open? A: read by hand, not executed. In this test and in the helpers it uses
  (`prepare`, `quarantine`, `run`, `apply`, `connect()` used as a context manager, `maker.begin()`) every connection is
  closed or committed on leaving its `with`; the pooled SQLAlchemy sessions are idle outside a transaction. I found no
  leaked lock holder, but this is reading, not proof. Another test's fixture teardown or a different session in the
  same database is not ruled out.
- Q: product change? A: no. The command refusing at once when busy is deliberate. `NOWAIT`, `lock_timeout`, `statement_timeout`
  and the lock list are untouched.
- Open (owner has not answered): whether to also add a retry; the brief prefers not to, because a retry could hide a real lock
  leak. None is added.

## Requirements

- R1. The shared `storage_case` fixture (disposable test database only, guarded by the existing `settings.env == "test"` and
  `butler_test` name assertion) sets `autovacuum_enabled = false` on the eight tables the command locks, so background
  autovacuum/autoanalyze does not take SHARE UPDATE EXCLUSIVE on them during tests. Idempotent.
- R2. Existing tests that expect `LockNotAvailable` keep passing: they use row locks and an advisory lock, unaffected.
- R3. A test pins that a SHARE UPDATE EXCLUSIVE holder still makes the command refuse with `LockNotAvailable`, and that the
  fixture's reloption is set on all eight tables.
- R4. No retry, no sleep, no timeout change. No migration or database grant: awaits no owner approval because none is made;
  the reloption is set only by test code on the disposable database.

## Known limit

Autovacuum to prevent transaction-ID wraparound ignores `autovacuum_enabled=false`; it is not expected in a short-lived test
database. Manual `VACUUM`/`ANALYZE` by another test would still conflict; none was found by grep in the backend tests.
