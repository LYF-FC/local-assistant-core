# Spec 096 — bounded capacity observation

Synthetic-only Gate 10 / OPS-09 / OPS-10 subset (capacity records only). Scope planned by A8 under the owner's standing delegation. Branch engineering until merged.

## Clarifications

1. **Categories:** exactly `database_storage` (bytes the database occupies) and `disk_headroom` (free bytes). They are labels for a recorded number; this slice measures neither.
2. **Endpoint:** `POST /api/v1/operations/capacity-status`. The scope text says `GET` and also says to copy `worker-status`, which is a protected `POST` (scope body, CSRF, audit write) like every operations view. The copy rule is followed.
3. **Probe:** interface only. `record` and `sample` accept injected probes; no host, disk or database-size probe ships and nothing in the application calls them.
4. **Writer:** none automatic. No worker loop or admin action records a sample, so outside synthetic tests every category reads `not_observed`.
5. **Migration:** `0042_capacity_observations`, chained from this base's only head `0041_recovery_observations`. Unmerged specs 093 and 095 also use 0042 (094 uses 0043); whichever merges later re-chains.
6. **Latest only:** one row per category, overwritten. No history is kept, so no trend can be derived yet.
7. **Bounds:** `observed` means the latest sample is at most 24 hours old, otherwise `stale`. A sample more than 5 seconds ahead of the check time is `stale` with a null age. Engineering bounds, not a policy.
8. **Value range:** integer 0 to 9007199254740991 (the largest integer the browser client reads exactly), enforced by the recorder and the database.

## Contract

- Table `public.capacity_observations`: `category` (primary key, closed to the two names), `recorded_at` (database clock), `value_bytes` (bigint in the range above). No host, path, mount, payload or error text.
- The runtime role has SELECT, INSERT and UPDATE on it, and no DELETE or TRUNCATE.
- Strict `{scope:"technical_admin"}`; the same session, CSRF, Origin, grant, lock and 2 s / 5 s timeout path as the other operations views. Without the grant: 403.
- Response: `schema_version`, `scope`, `actor_id`, `checked_at`, `valid_until` (+60 s), `fresh_within_seconds` (86400), `clock_skew_seconds` (5), and `categories` in fixed order, each with `key`, `state` (`observed`, `stale`, `not_observed`), `recorded_at`, `value_bytes`, `age_seconds`. `not_observed` has all three values null.
- One metadata-free `operations.capacity_status` event is committed before release, classified `operations_read`; failure withholds the response.
- `record` refuses an unknown category or out-of-range value. `sample` records nothing for a probe that raises or returns an invalid value, prints one fixed line without detail, and continues. A database write failure is handled the same way.
- Client: explicit load, strict parsing, 60-second validity, cleared on hidden tab, session change or failure; nothing persisted.

## Limits

- A record is a statement made by a writer, not a verified measurement.
- The API and workers share `butler_runtime`, so the database cannot prove which of them wrote a row.
- A restored database carries the source's rows.
- No host, NAS, certificate or remote-hardware probe, threshold, trend, report, alert, gate or register change.
