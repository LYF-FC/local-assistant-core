# Spec 110 — bounded synthetic asset and version catalogue

Synthetic-only Gate 10 / RND-01 subset: the latest recorded version statement for each asset in a closed catalogue, shown next to a separate owner-approved target version. Branch engineering until merged. It follows the spec 109 observation pattern (migration 0050).

## Source of the brief

The slice brief comes from the slice planner and was released by standing delegation. The owner's chat approval of 14 December 2026 is recorded in [DECISIONS.md](../../DECISIONS.md#synthetic-asset-and-version-catalogue--spec-110-approved-14-december-2026). That record fixes the two-table split, the runtime privileges, the stable unique identity, the closed status vocabulary and the synthetic-only limit. It does not fix the table or column names, the asset keys, the status words, the version format, the bounds, the endpoint or the audit event name. Those are this slice's proposals and are listed as open questions. The earlier A8 prototype was discovery only and nothing from it is carried over.

## Clarifications (engineering choices, not owner answers)

1. **Two tables.** `public.asset_version_targets` holds owner-approved target versions (administrative custody). `public.asset_version_observations` holds the latest synthetic statement per asset (runtime-writable). Neither table keeps history, so no trend can be derived.
2. **Stable unique identity.** The asset key is the primary key of both tables and is drawn from one closed catalogue (a CHECK constraint on each table): `application_backend`, `application_frontend`, `database_engine`, `local_answer_model`. The observation key is also a foreign key to the target key (`ON UPDATE RESTRICT`, `ON DELETE RESTRICT`). So an observation exists only for an asset that has an approved target, a target cannot be deleted or renamed while an observation points at it, and a second statement for the same asset overwrites the one row instead of adding a row. A trigger rejects any update that changes an observation's asset key, so the runtime role cannot move an observation to another asset.
3. **Observation record.** `status`, `observed_version` and `recorded_at`. Statuses (closed): `reported` (a version was stated), `absent` (the writer states the asset was not found) and `unreadable` (the writer states it could not read a version). A CHECK constraint requires `observed_version` for `reported` and forbids it for the other two. A status confers no approval, no compliance and no instruction to change anything.
4. **Version text.** Both tables bound a version to 1 to 32 characters matching `^[0-9A-Za-z][0-9A-Za-z._+-]*$` (a database CHECK; no spaces, paths, URLs or free text).
5. **Target record.** `target_version` and `approved_at` (database clock). Nothing in the application writes a target; the table is filled by separately authorized administrative custody. This slice ships no target seed, so outside synthetic fixtures every asset reads `not_observed` with no target.
6. **Database clock.** A trigger sets `recorded_at` on observations (and `approved_at` on targets) to the transaction time on every insert and update, as in migration 0050. The runtime role cannot choose it.
7. **Endpoint.** `POST /api/v1/operations/asset-version-status`, a protected POST with the same scope body, session, CSRF, Origin, grant, lock and 2 s / 5 s timeout path as `capacity-status` and the spec 109 views.
8. **Bounds (engineering bounds for the view, not policy).** `observed` means the latest record is at most 24 hours old, otherwise `stale`; a record more than 5 seconds ahead of the check is `stale` with a null age (the spec 109 rule, same code). The catalogue is exactly four assets; the response always has four rows in fixed order, so it cannot grow.
9. **Relation to the target.** The view derives `relation` at the check time: `matches_target` or `differs_from_target` when the status is `reported` and a target exists (exact string comparison), otherwise `not_comparable`. It is information only. It does not approve a version, start an upgrade or change a target.
10. **Writer.** None automatic. `record` accepts an asset, a status and a version and writes the observation row. Nothing calls it (a test keeps that true); no probe, worker loop, outbound request or upgrade ships.
11. **Audit.** One new metadata-free event, `operations.asset_version_status`, classified `operations_read` in the count-only audit summary function by migration 0051. The 0051 downgrade restores the 0050 mapping.
12. **Frontend.** A client parser and one read-only section on the operations panel. It loads only on an explicit button press, has no write control and no upgrade action. No browser test is added in this slice.

13. **Restore-script role baseline (fix).** At base `43728054` a standalone run of `scripts/test-db-restore.sh` (migrations applied, no earlier test step) stopped at the first `python -m app.work_storage` call with `Reviewed platform role setup must revoke PUBLIC database creation/temp privileges` (`work_storage.py:83`). Cause: `provision()` correctly requires that PUBLIC no longer holds database CREATE/TEMP, but the script only applied the reviewed baseline (`python -m app.runtime_role`, which revokes them) to the *restored* database, never to the source `butler_test`. In hosted CI the earlier `pytest -m integration` step happened to run `runtime_role` on `butler_test`, so the script depended on that hidden ordering. The fix makes the script apply `runtime_role` to the source database before the first provisioning. The invariant in `work_storage.py` is unchanged, and no migration, grant or application code changes. Because that script step touches no schema, grant or role definition, it needs no new owner decision; the migration and grants described below remain as already described.

## Contract

- Migration `0051_asset_version_catalogue`, chained from `0050_cert_model_observations`, creates both tables, the foreign key, the constraints `ck_asset_version_target_key`, `ck_asset_version_target_version`, `ck_asset_version_observation_key`, `ck_asset_version_observation_status`, `ck_asset_version_observation_version` and `ck_asset_version_observation_shape`, and the clock and identity triggers. It revokes all access from PUBLIC on both tables.
- Role configuration (`runtime_role.py`) grants `butler_runtime` SELECT, INSERT and UPDATE on `asset_version_observations`, and SELECT only on `asset_version_targets`. No DELETE, TRUNCATE, REFERENCES or TRIGGER on either, no INSERT or UPDATE on targets, no PUBLIC grant and no new role.
- Strict `{scope:"technical_admin"}`; without the grant: 403.
- Response: `schema_version`, `scope`, `actor_id`, `checked_at`, `valid_until` (+60 s), `fresh_within_seconds` (86400), `clock_skew_seconds` (5) and `assets` in fixed order, each with `key`, `state` (`observed`, `stale` or `not_observed`), `status`, `observed_version`, `recorded_at`, `age_seconds`, `target_version` and `relation`. A `not_observed` row has null `status`, `observed_version`, `recorded_at`, `age_seconds` and a `not_comparable` relation; its `target_version` is still shown when a target exists.
- One metadata-free audit event per read is committed before release; failure withholds the response.
- `record` refuses an unknown asset, status or version. A database write failure (including a missing target) prints one fixed line without detail.

## Reversible audit mapping

Upgrade redefines the count-only audit summary function with the 0050 list plus `operations.asset_version_status`. Downgrade redefines it with the 0050 list, so earlier classifications (recovery, worker, capacity, certificate, model) stay and the new event loses its `operations_read` classification. Tests prove both directions on PostgreSQL.

## Migration and grants: owner decision on record, wording and acceptance separate

Migration `0051`, the two tables and the `butler_runtime` grants are described here against the owner decision on record. That decision covers: migration `0051` after `0050_cert_model_observations`; separate observation and approved-target tables with a stable unique asset identity; runtime SELECT, INSERT, UPDATE on observations and SELECT only on targets; a closed status vocabulary that confers no approval; target custody outside the application; synthetic scope only. The migration and grants are this slice's engineering of that decision; they are not an owner answer to the open wording below.

- **Open wording.** Revision id, table and column names, the four assets, the three statuses, the version format, the bounds, the endpoint and the event name are proposals, not owner answers.
- **Technical acceptance.** The decision requires disposable PostgreSQL upgrade, downgrade, exact-privilege, PUBLIC, DELETE/TRUNCATE, target-write denial and association evidence, and independent review, before merge. Evidence for head `4085b994` is in the dated addendum of [convergence.md](convergence.md), with its limits. It is branch evidence, not an owner acceptance. Hosted CI and independent review have not happened, and nothing is merged.

Downgrade drops both tables and their trigger functions, so it deletes every observation and every target held in them. A restored database carries the source's rows.

## Limits

- An observation is a statement made by a writer, not a verified inspection of any asset. Only its time is guaranteed by the database.
- The API and any future writer share `butler_runtime`, so the database cannot prove who wrote an observation.
- A target is whatever administrative custody stored; the application cannot show who approved it.
- Only the table owner can age an observation, by disabling its trigger; tests and the restore fixture do that.
- No live probe, model startup, outbound request, external delivery, automated upgrade, threshold, trend, report, alert, gate or register change.

## Open questions (not answered by the owner)

1. Are the four assets and the version format the intended closed catalogue?
2. Are the three observation statuses (`reported`, `absent`, `unreadable`) the intended closed vocabulary?
3. Is the 24-hour freshness bound and 5-second skew tolerance acceptable here?
4. How and by whom are targets entered, changed and retired (administrative custody procedure), and should that be audited?
5. Is a single `asset-version-status` endpoint and event name right?
6. Which future spec defines the writer and what "reported" means for each asset?
7. Is the frontend section wanted before a browser test exists?
