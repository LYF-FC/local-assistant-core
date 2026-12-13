# Spec 108 plan

Tests only; one module, no product change.

1. **Module** `backend/tests/integration/test_mvp04_whole_mvp_scenario.py`, marker `integration`, one test in five labelled phases (P0–P4 in `spec.md`).
2. **Fixtures**: `ws` (fresh disposable database, restricted runtime role, signed-in synthetic user; already in the shared plugin set) plus a local `world` fixture that rebuilds the 085 calendar world (`World`, `Clock`, `SyntheticWriter`) on that database and exposes the scenario tuple the 085 helpers expect.
3. **Fault injection** imported from the 085 module: `OutageDestination` (offline or full), `calendar_offline`, `stop_answer_service`. New: a socket recorder (`watched_sockets`) for the no-cloud-fallback probe.
4. **Counting**: `ledger()` reads filing `filed` events, reminder `delivered` events and calendar change numbers on a new unpooled connection, before and after a replay round.
5. **Unique names**: each filing uses `manual_source` with a unique file name, because the same destination path cannot be requested twice (409).
6. **Rejected**: running in the shared `scenario` database (undeletable audit and history rows, polluted household-wide counts); reimplementing the fault harness; asserting a paused state or capacity reason that does not exist.
7. **CI**: no workflow change; the existing `pytest -m integration` job collects the module. Collection is checked locally with `--collect-only`.
8. Findings go to `convergence.md`. Status records are updated in the A6 step.

Risk: the author could not run the module against PostgreSQL; an earlier bridge run failed on the socket recorder (the answer transport runs in a child process), and a later bridge full-suite run on 7e098f4 was reported passing but is not citable. Mutation checks and an independent repeat are pending. `convergence.md` lists what depends on that.
