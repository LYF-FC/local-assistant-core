# Spec 085 — MVP-04 "offline and model failure" (Gate 8), synthetic characterisation of parts of the gate

## Authority, scope and outcome

Tests and spec only, on synthetic data; this contract relies on no recorded owner decision and grants no authority. [PROJECT_MASTER.md](../../PROJECT_MASTER.md) owns status and [MVP_ACCEPTANCE.md](../../docs/MVP_ACCEPTANCE.md) gate 8 owns the requirement. This contract adds **tests and this record only**: no production behaviour, migration, frontend, authority or status change. It follows the characterisation pattern of [077](../077-mvp01-bad-connection-day/spec.md).

Outcome: one PostgreSQL integration module that records what the merged system does today when inference, an external source, a destination or destination capacity goes away and comes back, and a list of the places where gate 8 asks for something the system does not do.

All outages are **simulated**: a closed loopback port (answer service), a provider factory that raises (calendar), an in-memory destination that raises (filing), an injected `ENOSPC` (capacity). Nothing is disconnected, stopped or filled for real.

## Scenarios

| ID | Gate 8 clause | Characterised behaviour | Tests (`test_s…`) |
|---|---|---|---|
| S1 | "Stop inference: manual UI, deterministic reminders and operational status continue." | With the answer service refusing connections: a due reminder is delivered once even when the worker is SIGKILLed before or after commit; a manual task can still be created (API, not browser); the document answer is `unavailable`, `model_invoked` false, no passages, source excerpts kept, audited; both operations reads answer. Reminder delivery has no inference dependency, so this shows independence by construction. | `s1_a_stopped_model…[before_commit, after_commit]`, `s1_the_document_answer…`, `s1_operational_status…` |
| S2 | "external data visibly stale and external work queued" | A provider calendar goes to `retry_wait` with `provider_unavailable`; cursor, changes and last success are kept; the version 2 briefing shows last-known events marked `unavailable` with `as_of`. Without any attempt it turns `stale` after 24 hours. A filing nobody can run stays `pending` and shows in the work-status `filing` queue as overdue; against an unreachable destination it stays `unknown`, written once only, listed to its owner. | `s2_an_offline_calendar…`, `s2_filing_waits…` |
| S3 | "Exhaust NAS/spool capacity and expose paused/failed filing." | Filing ends `failed` / `attempts_exhausted` after three attempts and is listed as such. Generic destination raising `ENOSPC`: each raise is ambiguous (`unknown`), lookup absence retries. Pilot-folder adapter with `ENOSPC` while staging: transient retries (`pending` / `transient_error`), then `failed`; nothing at the approved name. | `s3_a_full_destination…`, `s3_the_pilot_folder…` |
| S4 | "Restore dependencies without duplicate work." | Model, calendar and destination fail together and return: one filing effect, one reminder delivery, each calendar change applied once, repeat passes change nothing, verified on new unpooled connections. A calendar outage beyond five attempts needs an explicit owner sync, which then applies the change once. | `s4_restoring_everything…`, `s4_a_calendar_outage…` |

## Findings (today's behaviour; each is an owner decision, none changed here)

| ID | Gate 8 expectation | What the system does |
|---|---|---|
| F1 | operational status shows the outage | `operations/read` reports `local_answers: configured_unverified` while the service refuses connections; it never probes. `workers` is `unknown`. |
| F2 | external data visibly stale | The briefing's boolean `stale` stays false for 24 hours after the last success even while sync is failing. Version 2 (`horizon_days`) says `source_state: unavailable`; the version 1 response has no such field. This covers the API only; what each screen renders was not checked here. The test asserts `stale` just after the failure; the 24-hour flip of this boolean is read from the code, not asserted. |
| F3 | operational status | Work-status does not observe calendar sync (`not_observed`). |
| F4 | paused/failed filing | There is no paused state and no capacity reason: capacity exhaustion ends as the generic `attempts_exhausted`. |
| F5 | recovery drains queued work | A filing that failed on capacity does not resume when space returns, and requesting the same plan revision replays the failed record. The owner has to change and approve the plan again (the existing UI text says so); that recovery path is not exercised here. |
| F6 | operational status shows failed filing | A `failed` filing is in no work-status queue; it is visible to its owner only (filing list; the attention inbox of spec 071 was not exercised here). |
| F7 | capacity exposure | `storage_capacity` is always `unknown`. No capacity of NAS, archive or spool is measured; "paused filing" before an attempt does not exist. |
| F8 | recovery without intervention | After five failed attempts a calendar source is `failed` and the scheduled pass never retries it; only an explicit sync does. |

## Not covered

- The gate's internet-disconnected clause (local chat, documents, records and jobs remain useful) has no scenario.
- Real internet loss, real model stop, real NAS or spool exhaustion, provider outage, host restart: owner procedures.
- Browser/UI behaviour while offline; "local chat" as a conversation surface (only the document-answer path is exercised).
- External notification delivery, approved jobs and routines during an outage (their own specs hold their retry rules).
- Capacity exhaustion of the document archive or of PostgreSQL itself, and "spool" intake.
- The durable synthetic ledger under outage is already characterised by spec 077 and is not repeated.

## Evidence

Command, against a disposable PostgreSQL only (database name starting `butler_test`, settings as in the `ci.yml` integration job):

```bash
cd backend
BUTLER_RUN_DB_TESTS=1 uv run --locked pytest -m integration --allow-hosts=127.0.0.1 \
  tests/integration/test_mvp04_offline_model_failure_postgres.py
```

Fixtures are synthetic and reused: `scenario`/`runtime_engine` (restricted role), the calendar synthetic writer, the filing, folder and reminder helpers. A run result is recorded in the pull request, not here; a skipped run is not a pass.

## Acceptance

None claimed. Whether this counts as gate 8 evidence is the owner's decision; real outage rehearsals remain with the owner.
