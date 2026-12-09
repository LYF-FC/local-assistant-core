# Spec 095 — worker heartbeat and liveness observation

Synthetic-only Gate 10 / OPS-09 subset (worker portion only). Branch engineering until merged (PR #124). **Owner approval pending** for the new runtime-role insert and update grant on `worker_heartbeats` and the `operations_read` audit classification; unlike spec 084 there is no recorded approval in `DECISIONS.md` yet.

## Clarifications

1. **Recovery view:** `worker_heartbeat` is removed from the recovery observation's `not_observed` list, on server and client, because Butler now observes it in its own view. The other four entries stay.
2. **Emitters:** the five workers that have a `--loop` resident mode: `routine_worker`, `reminder_worker`, `notification_worker`, `filing_worker`, `calendar_worker`. Not observed: `worker` (one-shot job runner), `work_capture_worker`, `work_confirmation_worker`, `work_notes_worker` (one-shot).
3. **`--loop` only:** a `--once` run records nothing, so a one-shot pass never reads as a running process.
4. **Bounds:** a worker records at the start of each loop iteration. `alive` means the latest record is at most 360 s old. The default pause is 30 s; the filing worker's largest configurable pause is 300 s, and 360 s covers it. 5 s clock-skew tolerance.
5. **Write failure:** record and continue. The worker prints one fixed line and runs its pass; the view then shows the gap.

## Contract

- A migration (`0044_worker_heartbeats`, chained on `0043_routine_delegation`) adds `public.worker_heartbeats`: `worker` (primary key, closed to the five names) and `last_heartbeat_at` (database clock). At most five rows; each beat overwrites its row. No host, process id, payload, error or free text.
- The runtime role has SELECT, INSERT and UPDATE on that table, and no DELETE or TRUNCATE.
- Protected POST `/api/v1/operations/worker-status`, strict `{scope:"technical_admin"}`, same session/CSRF/Origin/grant path and 2 s / 5 s timeouts as the other operations views.
- Response: `alive_within_seconds` (360), `clock_skew_seconds` (5), `workers` in fixed order with `key`, `state`, `last_heartbeat_at`, `age_seconds`, and the `not_observed` list.
- States: `never_observed` (no record; both values null), `alive`, `stale`. A record more than 5 s ahead of the check time is `stale` with a null age: it is never counted as alive. Up to 5 s ahead is age 0.
- One metadata-free `operations.worker_status` event is committed before release, classified `operations_read`; failure withholds the response.
- Client: explicit load, strict parsing, 60-second validity, cleared on hidden tab, session change or failure; nothing persisted.

## Limits

- A heartbeat shows that a loop reached an iteration. It does not show that a pass succeeded, that work is progressing or that the worker is healthy.
- The pause plus the pass duration must stay under 360 s. The filing worker's largest pause is 300 s, so a pass longer than 60 s at that setting, or any pass longer than 360 s, reads as `stale` although the process exists.
- The shipped Compose command starts `calendar_worker` with `--once`, which records nothing, so a Compose-deployed calendar worker always reads `never_observed`; that is expected until it runs with `--loop`.
- There is one row per worker name. Two processes with the same name are indistinguishable and one hides the other's stall.
- Downgrading the migration drops the table and deletes every recorded heartbeat.
- The bound is an engineering bound, not an SLA or alerting policy. There is no alerting, polling or automatic action.
- The API and the workers share the `butler_runtime` role, so the database cannot prove which of them wrote a row.
- A restored database carries the source's rows; for up to 360 s they can read as `alive`.
- No NAS, capacity, certificate, backup, model or remote-hardware observation, and no change to any gate status, verification or acceptance (the master and register record this as branch engineering only).
