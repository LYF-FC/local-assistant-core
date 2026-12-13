# Spec 108 convergence

Branch engineering on `codex/muse-spec108-durable`, based on `main` at `aff0535` (which contains `8890007`). Tests and records only.

## Implemented

- `backend/tests/integration/test_mvp04_whole_mvp_scenario.py`: one PostgreSQL integration test, `test_gate_8_whole_mvp_outage_and_recovery_in_order`, covering phases P0 to P4 of `spec.md`, with the Spec 085 fault harness imported, a socket recorder for the no-cloud-fallback probe, and a durable ledger read on fresh unpooled connections.
- `spec.md`, `plan.md`, `tasks.md`, this file.
- No production code, migration, grant, frontend, endpoint, audit event or permission change.

## What was tested, at which level

| Check | Level | Result |
|---|---|---|
| `ruff format --check` and `ruff check` on the whole backend (inside `make backend`) | static | passed |
| `pytest --collect-only -m integration` on the new module | collection | 1 test collected |
| `pytest -m integration` on the new module without the PostgreSQL opt-in | local, no database | 1 skipped. This is a skip, not a pass. |
| `make policy` (repository policy, CI scope, MVP-01 owner, preflight, cobrain, readiness scripts) | repository | passed |
| `pytest -m 'not integration'` (the unit part of `make check`) | unit | 3032 passed, 51 failed, 652 errors, all in `test_recovery_set_*`, `test_recovery_staging` and one test in `test_calendar_fetch`. These modules do not import the new files and are unrelated to this change. They were not investigated; this machine runs Python 3.14 while CI uses 3.12, which is one possible cause and has not been confirmed. `make check` as a whole therefore did **not** pass here. |
| The scenario against disposable PostgreSQL | integration | Not run by the author here (no PostgreSQL, no Docker). The bridge's disposable-container validation of the full integration suite on head 7e098f4 was reported as passing (`failures=0`) by the integrator; that is a local receipt, it shows no per-test count for this module, and it is not shown on hosted CI. Not asserted as proof here. |
| Mutation checks (skip reminder dedup; drop the `retried` step or double-apply calendar change 2; point the control port at a wrong address) | integration | **pending, not executed** |
| Independent repeat run on the exact merge head (T9) | integration | **pending, not executed** |
| Foundation CI collection of the module | hosted CI | **not shown**. The workflow runs `pytest -m integration`, which selects the module by its marker; this is read from `ci.yml` and the local collection above, not observed on a CI run. |
| Frontend part of `make check` (`npm ci`, tests, build) | frontend | not run; nothing in the frontend changed |
| Browser tests, `scripts/test-containers.sh` | browser | not run; no browser test was added, so nothing needed switching on |

## Remaining

- The first real execution of the scenario is on PostgreSQL. It was written from the behaviour Spec 085 recorded and from reading the helpers, without being run, so these points may need a fix on the first run:
  - the `ws`-based `world` fixture standing in for the 085 scenario tuple (`ws.db.owner` as the admin session maker);
  - the P0 `reviewed_unique_source` / healthy-model stub and the `answers.*` audit counts (set of names asserted, one `unavailable` per ask);
  - the socket recorder: the bridge's disposable-PostgreSQL run at 24dcc319 reported 1 failed (the scenario) because the recorder captured no adapter attempt. Cause found by reading the code: the answer adapter reaches the closed port from a separate child process (`app.local_answer_transport`), which a socket patch in the test process cannot observe. The test now starts only that child through a shim that logs each connect address to a file in pytest's temporary directory, then runs the transport module unchanged; unrelated subprocesses run normally. The positive loopback control and the no-non-loopback (no cloud fallback) assertion are kept. This fix has passed targeted `ruff check` and `ruff format --check` only; it has **not** been run against PostgreSQL by me, so the shim and the control assertion are unproven until the bridge's disposable run;
  - the exact numbers `put_calls` (offset by one write attempt in P1, by `MAX_ATTEMPTS` in P3, unchanged in the replay round) and the ledger values.
- Mutation checks and an independent repeat on the exact merge head are pending and not executed. Hosted CI results are not yet available.
- Bounds on what the scenario observes: P1 reads the task list and the answer excerpt, not a records read; the P2 no-inference guard only patches `select_passages`; the P4 healthy ask is a stubbed recovery check with the adapter still on the closed port; filing B in P1 is attempted once and not written; the socket probe sees Python sockets in the test process and the answer transport child only (not libpq, DNS, other processes or a real network).
- Findings F1–F7 and Spec 085 F8 are open owner decisions (stale boolean, work-status not observing calendar sync, no paused state, capacity always unknown, failed filing not resuming, failed filing outside every queue, failed calendar source). None was changed.
- Not covered: real outages, browser/offline UI, approved jobs and routines, "internet down, local model up", restart proof.
- Open questions in `spec.md` are unanswered by the owner.

## Not claimed

Integration into `main`, verification, or acceptance of Gate 8. Records outside this folder (project master, feature register, acceptance matrix) are updated in the A6 step.
