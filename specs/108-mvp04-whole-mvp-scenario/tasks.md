# Spec 108 tasks

Written after `spec.md` and `plan.md` in intent; the code followed.

- [x] T1 Read AGENTS.md, SPEC_KIT.md, the Spec 085 module and spec, and the fixtures it uses (`ws`, `World`, `requested`, `setup`).
- [x] T2 `world` fixture on the fresh database.
- [x] T3 P0 healthy baseline and baseline ledger.
- [x] T4 P1 internet disconnected: local surfaces, queued work, socket probe.
- [x] T5 P2 inference stopped, with an inference-forbidden guard.
- [x] T6 P3 capacity exhaustion; findings F4, F6, F7.
- [x] T7 P4 restore, replay round, ledger equality on fresh connections.
- [x] T8 `ruff format --check` and `ruff check` pass; `pytest --collect-only` collects the test under `-m integration`; the module skips (as designed) without the PostgreSQL opt-in.
- [ ] T9 Run the module twice against a disposable PostgreSQL on one head. **Pending, not executed.** One full-suite disposable pass on 7e098f4 was reported by the bridge, not a double run of this module; mutation checks are also pending.
- [x] T10 `convergence.md`.

Consistency check (plan, spec, tasks, code): each phase in `spec.md` has a section in the module and a task; the plan's rejected options appear nowhere in the code; no task claims a run that was not made.
