# Spec 109 — bounded synthetic certificate and model observations

Synthetic-only Gate 10 / OPS-09 / OPS-10 subset: the latest recorded certificate-validity and model-availability statements. Branch engineering until merged. It is built on the spec 095 (worker) and spec 096 (capacity) observation pattern.

## Source of the brief

The slice brief comes from the slice planner and was released by standing delegation. The owner's chat approval of 14 December 2026 is recorded in [DECISIONS.md](../../DECISIONS.md#synthetic-certificate-and-model-availability-observations--spec-109-approved-14-december-2026). That record bounds the migration, the grant and the synthetic-only limit. It does not fix the names, key catalogues, states, bounds or endpoints below. Those are this slice's proposals and are listed as open questions.

## Clarifications (engineering choices, not owner answers)

1. **Tables:** `public.certificate_observations` and `public.model_availability_observations`, one latest row per key, overwritten. No history, so no trend can be derived.
2. **Certificate keys (closed):** `local_https` and `remote_access`. They are placeholder labels for a recorded statement. This slice does not read, parse or probe any certificate.
3. **Model keys (closed):** `local_answer_model` and `embedding_model`. They are labels for a recorded statement. No model is started or contacted.
4. **Certificate record:** `expires_at`, the expiry the writer states (range 2000-01-01 to 2100-01-01, a database constraint). The database sets `recorded_at`.
5. **Model record:** `availability`, either `available` or `unavailable`, as stated by the writer. The database sets `recorded_at`.
6. **Database clock:** a trigger per table overwrites `recorded_at` with the transaction time on every insert and update, as in migration 0045. The runtime role cannot choose it.
7. **Endpoints:** `POST /api/v1/operations/certificate-status` and `POST /api/v1/operations/model-status`. Both are protected POSTs like every operations view (scope body, CSRF, audit write), copying `capacity-status`.
8. **Bounds (engineering bounds for the view, not policy):** `observed` means the latest record is at most 24 hours old, otherwise `stale`. A record more than 5 seconds ahead of the check time is `stale` with a null age. For certificates, `validity` is derived from the stated expiry at the check time: `expired` (expiry at or before the check), `expiring` (within 30 days), `valid` (later).
9. **Writer:** none automatic. `record` accepts a value and writes it. No probe interface, worker loop or administrator action ships, so outside tests every key reads `not_observed`.
10. **Audit:** two new metadata-free events, `operations.certificate_status` and `operations.model_status`, are classified `operations_read` in the count-only audit summary function by migration 0050. The 0050 downgrade restores the 0045 mapping.
11. **Frontend:** a client parser and one section that loads both views explicitly (two audited reads per load). No browser test is added in this slice.

## Contract

- Migration `0050_cert_model_observations` (shortened to fit the 32-character version column), chained from `0049_connector_policy`, creates both tables, closed-key and range CHECK constraints with names `ck_certificate_observation_key`, `ck_certificate_observation_expiry`, `ck_model_observation_key` and `ck_model_observation_availability`, and the two clock triggers. It revokes all access from PUBLIC.
- The runtime role is granted SELECT, INSERT and UPDATE on the two tables by role configuration (`runtime_role.py`). It gets no DELETE or TRUNCATE. No new role is created.
- Strict `{scope:"technical_admin"}`, with the same session, CSRF, Origin, grant, lock and 2 s / 5 s timeout path as the other operations views. Without the grant: 403.
- Certificate response: `schema_version`, `scope`, `actor_id`, `checked_at`, `valid_until` (+60 s), `fresh_within_seconds` (86400), `clock_skew_seconds` (5), `expiring_within_seconds` (2592000) and `certificates` in fixed order, each with `key`, `state`, `recorded_at`, `expires_at`, `validity`, `age_seconds`. A `not_observed` row has all four values null.
- Model response: the same envelope without `expiring_within_seconds`, and `models` with `key`, `state`, `recorded_at`, `availability`, `age_seconds`.
- One metadata-free audit event per read is committed before release; failure withholds the response.
- `record` refuses an unknown key or an invalid value. A database write failure prints one fixed line without detail.

## Migration and grants: owner decision on record, wording and acceptance separate

Migration `0050`, the two tables and the `butler_runtime` grant are described here. The owner decision in [DECISIONS.md](../../DECISIONS.md#synthetic-certificate-and-model-availability-observations--spec-109-approved-14-december-2026) (recorded in commit `188a927`, unchanged by this slice) covers: migration `0050` for two tables holding the latest synthetic certificate-validity and model-availability observations; a `butler_runtime` grant limited to SELECT, INSERT and UPDATE on those two tables (no DELETE, TRUNCATE, PUBLIC grant or new role); closed key catalogues; database timestamps; counting of the administrator reads in the audit summary; synthetic fixtures only. Real probes, model startup, provider calls and delivery stay outside it.

Two things are kept apart:

- **Open wording.** The decision does not name the revision id, table and column names, the concrete keys, the bounds, the endpoints or the audit event names. Those are this slice's proposals and are the open questions below. No owner answer to them is recorded.
- **Technical acceptance.** The decision requires disposable PostgreSQL migration, downgrade, grant and denial evidence and independent review before merge. Evidence for the exact head is in [convergence.md](convergence.md); it is evidence, not an owner acceptance, and no review or merge has happened.

Downgrade drops both tables and their trigger functions, so it deletes every recorded observation, and restores the 0045 audit mapping. A restored database carries the source's rows.

## Limits

- A record is a statement made by a writer, not a verified certificate or model check. Only its time is guaranteed by the database.
- The API and any future writer share `butler_runtime`, so the database cannot prove who wrote a row.
- Only the table owner can age a row, by disabling its trigger; tests and the restore fixture do that.
- No certificate probe, model startup, provider call, threshold, trend, report, alert, delivery, gate or register change.

## Open questions (not answered by the owner)

1. Are the certificate keys `local_https` and `remote_access` and the model keys `local_answer_model` and `embedding_model` the intended closed catalogues?
2. Is a 30-day `expiring` bound, a 24-hour freshness bound and a 5-second skew tolerance acceptable?
3. Are separate `certificate-status` and `model-status` endpoints and two audit event names right, or should one view serve both?
4. Should the existing `certificates` component and the `certificate_validity` not-observed entry in other views change once a writer exists? This slice leaves them unchanged.
5. Which future spec defines the writer, and what does "available" mean for a model?
6. Is the frontend section in this slice wanted before a browser test exists?
