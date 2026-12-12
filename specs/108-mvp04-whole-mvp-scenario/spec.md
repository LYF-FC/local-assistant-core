# Spec 108 — MVP-04 whole-MVP offline and model-failure scenario (Gate 8), synthetic evidence

## Authority, scope and outcome

Tests and records only, on synthetic data. [PROJECT_MASTER.md](../../PROJECT_MASTER.md) owns status and [MVP_ACCEPTANCE.md](../../docs/MVP_ACCEPTANCE.md) Gate 8 owns the requirement. This spec adds **one PostgreSQL integration test module and this record**: no production behaviour, migration, database grant, frontend, endpoint, audit event, permission or status change.

The brief is "the slice brief": it came from the slice planner (A8), and was cleared by A1 for MVP scope. The owner's order of 9 December 2026 in [DECISIONS.md](../../DECISIONS.md) ("MVP scope, order and calendar coupling") is to build the remaining synthetic-buildable MVP gaps first; that order is the only owner decision cited here, and it neither accepts a gate nor approves this slice's behaviour. Gate 8 acceptance, merge and every behaviour decision below stay with the owner.

Outcome: the Gate 8 sequence — disconnect, stop inference, exhaust capacity, restore — scripted once, in that order, against the merged system, with durable counts that separate effects that existed before the outage from effects that were waiting during it.

## Clarifications

1. Tests only; every unexpected behaviour is recorded as a finding. None is fixed and none is asserted as an unimplemented contract.
2. Fault injection reuses the Spec 085 harness by import (`OutageDestination`, `calendar_offline`, `stop_answer_service`, `private_source`, `briefing`, `observed`, `fresh`). The only new mechanism is a socket recorder (item 4).
3. The scenario runs in the fresh-database `ws` fixture, not the shared migrated database. It creates audit rows and sealed filing and reminder history that nobody can delete, and a fresh database also makes every household-wide count this test's alone. The 085 helpers take a scenario tuple, so the module builds one from `ws`.
4. "No cloud fallback" is probed, not assumed. While the outage is on, `socket.socket.connect` and `connect_ex` are wrapped to record addresses in the test process, and the answer transport child process (`app.local_answer_transport`, which makes the adapter's connection) is started through a shim that logs its connect addresses to a file read back by the test. The assertions: the answer adapter reached for the closed loopback port (a control that the recorder sees it), and no non-loopback address was attempted. This shows only that Python sockets in the test process and in the answer transport child were not connected to non-loopback addresses. It does not cover other processes, DNS or a real network. The slice brief said this mirrors the Spec 087 suite; 087 is a cross-user leakage sweep and has no egress probe, so the probe is new here.
5. The harness cannot tell "internet down" from "inference down" for the answer path: the answer service is local and the only simulation is a closed loopback port. P1 and P2 therefore use the same stopped answer service. "Internet down, local model still up" is not simulated here (Spec 085 S4 stubs the model on return, the closest existing evidence).
6. Each phase asserts only behaviour Spec 085 already recorded as today's, so a failure points at a regression or an interaction, not at a new contract.

## Open questions (none answered by the owner)

- Does this scenario, with Specs 085 and 087, satisfy the Gate 8 row "whole-MVP outage/recovery tests remain"? Owner only.
- Should a browser-level offline walkthrough be built as a follow-up?
- Are approved-job and routine outage behaviour in scope for Gate 8? They are not exercised here.
- The behaviour questions in the findings (stale boolean, paused state, capacity exposure, failed-filing recovery, failed calendar source).
- Is a real-outage rehearsal on the production host wanted before acceptance?

## Scenario

One test, `test_gate_8_whole_mvp_outage_and_recovery_in_order`. A ledger on fresh unpooled connections counts, per filing, `filed` history events; per reminder, `delivered` events; and the applied calendar change numbers.

| Phase | What is arranged | What is asserted |
|---|---|---|
| P0 healthy baseline | Model answers (stubbed locally), reminder R0 delivered, filing A filed, calendar synced (change 1). | Ledger: A filed once, R0 delivered once, changes `[1]`; one destination write. |
| P1 internet disconnected | Answer service refuses connections, calendar provider raises, destination unreachable, all together. | Manual task created and read back through the task list (no other records read is checked). Document answer `unavailable`, `model_invoked` false, no passages, excerpt kept, audited as prepared and unavailable. Reminder R1 delivered once and skipped on repeat. Calendar `retry_wait`, last-known events shown with `source_state: unavailable` and `as_of`. New filing B accepted and `pending`, overdue in the observer, then `unknown` after an unreachable write, attempted once (one destination `put` call, nothing written; the destination's write count stays at one), listed as `unknown`. Socket recorder shows the closed port and no non-loopback attempt. Baseline ledger entries unchanged; B and calendar change 2 not applied. |
| P2 inference stopped | Answer service still stopped; any inference call is made to fail loudly. | Reminder R2 delivered once and skipped on repeat with no call to the answer adapter's passage-selection entry point (`app.answer_adapter.select_passages`, patched to fail). This guard only catches a reminder path that uses that symbol; it does not prove no inference happens by any route. Manual task still created; `operations/read` answers (api and database observed, `local_answers` configured-unverified, workers unknown); `work-status` answers with its four queues and lists calendar sync as not observed. |
| P3 capacity exhausted | Destination reachable but out of space (injected `ENOSPC`). | Filing C ends `failed` / `attempts_exhausted` after the bounded attempts and is listed as failed; the filing API knows no `paused` state; the failed filing is in no work-status queue; `storage_capacity` is `unknown`; B is untouched. |
| P4 restore, no duplicates | Destination, space and calendar return. The model is **not** restored: the adapter still points at the closed port, and the healthy ask is a stubbed recovery check (`select_passages` patched), which shows the answer path handles a healthy result, not that a local model came back. | B drains `retried` then `filed`; calendar change 2 applied by the automatic path; C does not resume (finding F5); ledger: A and B filed once each, C zero, R0–R2 delivered once each, changes `[1, 2]`; a second round of every pass changes nothing (destination `put` calls and ledger identical); final states read on fresh connections. |

## Findings (today's behaviour; each is an owner decision, none changed here)

Carried forward from Spec 085 and re-asserted in this sequence:

| ID | Observed |
|---|---|
| F1 | `operations/read` reports `local_answers: configured_unverified` while the answer service refuses connections; it is never probed. `workers` is `unknown`. |
| F2 | The briefing's boolean `stale` is false right after a failed sync; version 2 says `source_state: unavailable`. API only; screens not checked. |
| F3 | Work-status does not observe calendar sync. |
| F4 | No `paused` filing state and no capacity reason; exhaustion ends as `attempts_exhausted`. |
| F5 | A filing that failed on capacity does not resume when space returns. |
| F6 | A `failed` filing is in no work-status queue. |
| F7 | `storage_capacity` is always `unknown`. |
| 085 F8 | A calendar source that exhausted its retries is not retried by the scheduled path. Not re-exercised here; Spec 085 S4 covers it. |

No finding is new in this slice. The module's own first disposable-PostgreSQL run failed on the socket recorder; the fix was followed by a full disposable integration-suite pass on head 7e098f4 reported by the bridge validation log and the integrator, but that log is a local receipt, shows no per-test result for this module, and is not citable in the repo. Pass results for the module belong in the pull request checks; the mutation checks and an independent repeat run are pending (see convergence.md).

## Not covered

- Real internet loss, real model stop, real NAS, spool or PostgreSQL exhaustion, provider outage, host restart: owner procedures.
- Browser and UI behaviour while offline; "local chat" as a conversation surface (only the document-answer path).
- Approved jobs, routines and external notification delivery during an outage.
- "Internet down, local model up" (clarification 5).
- Restart proof: everything runs in one process against one database.

## Migration and database grants

None. No migration, grant or role change is made or needed. A paused filing state or capacity measurement would need a migration and grants; those are the owner's decision and await owner approval.

## Evidence

Command, against a disposable PostgreSQL only (database name starting `butler_test`, settings as in the `ci.yml` integration job):

```bash
cd backend
BUTLER_RUN_DB_TESTS=1 uv run --locked pytest -m integration --allow-hosts=127.0.0.1 \
  tests/integration/test_mvp04_whole_mvp_scenario.py
```

The hosted Foundation CI integration job runs `pytest -m integration`, so it collects this module without a workflow change. `scripts/test-containers.sh` is for browser tests and is not involved. PostgreSQL results belong in the pull request; a skipped run is not a pass.

## Acceptance

None claimed.
