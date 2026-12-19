# Plan: spec 114

Implements `spec.md` in this folder. Base `2d9402c7890edf6c3f9a2712c8debfc6444b6217` (merge-base with origin/main; the slice brief started from `93d4a6c95adc2689b66454b8db50c4c641ad650a`).

## Design decisions

1. **Provenance is one sealed column, not a flag in configuration.** Mode alone cannot say what a queued request was allowed to do. `filing_executions.folder_consent` (`NULL` = pilot; 64 hex = consent digest) lives on the row the worker already locks, so claim and publication read it with no extra query. The alternatives were rejected: the event snapshot is closed by trigger to fifteen keys; an audit lookup would make authority depend on a log. The cost is a migration, which is a draft awaiting owner approval (see spec.md).
2. **The digest is recomputed, not trusted.** The request computes it from the values it is about to store; the claim and the publication recompute it from the locked row and source. Equality proves that owner, scope, document, source revision, plan revision, the original's SHA-256 and size, the destination identity and the root are still the consented ones. No second copy of any of those values is kept.
3. **Pilot compatibility by construction.** `folder_consent IS NULL` takes the existing path (allow-list) in every valid mode. The alpha path is an added branch, never a relaxation of the old one.
4. **The mode is a function, not a boolean.** `filing.folder_mode()` returns `pilot`, `family_alpha` or `None`; every caller treats `None` as closed. A typo cannot open anything.
5. **No new cancel reasons.** An alpha request that stops being authorised is cancelled as `plan_changed` (as an allow-list change already is); revocation and restoration keep `authority_expired`. `ck_filing_reason` is untouched.
6. **No change to the destination code.** `FolderDestination.publish`, the lock, the evidence, the marker, the link and the lookup are not edited. Only `acceptable_original` gains a keyword argument.

## Changes by file

| File | Change |
|---|---|
| `backend/app/config.py` | `filing_folder_mode: str = "pilot"` (env `BUTLER_FILING_FOLDER_MODE`) |
| `backend/app/filing.py` | `MODE_*`, `folder_mode()`, `AlphaConsent`, `Request.alpha_consent`, `consent_digest()`, `consent_authorizes()`, `folder_refusal` takes the consent and the mode, `request()` stores and replays the digest, `folder_advertised()` honours alpha, `scrub_for_document` clears the digest |
| `backend/app/folder_destination.py` | `acceptable_original(..., consented=False)` |
| `backend/app/filing_worker.py` | `folder_original` checks the row's provenance (`filing.consent_authorizes`) and passes `consented`; the two call sites already cancel as `plan_changed` |
| `backend/app/models.py` | `FilingExecution.folder_consent`, `ck_filing_consent` |
| `backend/alembic/versions/0054_filing_alpha_consent.py` | owner-approved migration (column, CHECK, replaced binding function, refusing downgrade) |
| `infra/core/local-folder-pilot.override.yml` | pass `BUTLER_FILING_FOLDER_MODE` to the API and the worker; the worker no longer requires a non-empty allow-list (an alpha install may have none) |
| `docs/LOCAL_FOLDER_PILOT.md` | the alpha mode, the consent, how to turn it off |
| Tests | `backend/tests/test_filing_alpha.py` (in-process, SQLite), `backend/tests/integration/test_filing_alpha_postgres.py` (disposable PostgreSQL, `ws` fixture), head references to 0054 in `test_calendar_schema.py`, `test_recovery_staging_postgres.py`, `test_needs_candidate_states_postgres.py`, `test_pdf_upload_limits_postgres.py`, `scripts/test-db-restore.sh` |

## Validation plan (and what can run here)

- **In-process (runs here):** a generated synthetic PDF of 200 KiB (above 128 KiB, unlisted) goes through upload, review, an approved plan, the separate consented request, the worker, and a byte-identical file at the exact path. Negative cases: no consent, consent in pilot mode, invalid mode, wrong owner, wrong scope, stale document revision and review revision, wrong digest, wrong size, wrong path, wrong root id, unactivated root, changed bytes after the request (digest check at claim), collision with a foreign file, mode switched back with old alpha work pending, pilot work queued then the mode changed with the list emptied, revoked and re-activated authority, replay (same and different consent), cancel, forgetting (scrub clears the digest), exact 8 MiB bound and one byte over, unmarked root.
- **Disposable PostgreSQL (written here, not run here):** real seal and binding trigger text, the CHECK, the runtime role's rights, the migration round trip, a consented filing on the restricted role through the worker, the request refused for each wrong value. All in the `ws` fixture, because a filed row cannot be deleted and would block the downgrade tests that follow.
- **Browser:** added by the follow-up (`t_330116a8`): two cases in `frontend/browser/invoice-ux.spec.ts`, mocked API, in the lane hosted CI already runs. No real-folder browser test: no folder harness is reachable from hosted CI or this worktree.
- **Recorded Mini case:** not possible here (no Docker or PostgreSQL); stated in convergence.md.

## Sequence

1. spec.md, plan.md, tasks.md (this folder), then check them against each other.
2. Config, model, migration; filing request and worker; destination argument.
3. In-process tests, then PostgreSQL tests, then head references and the restore script.
4. Docs and the override file.
5. `make check`, convergence.md, commit.

## Risks carried into implementation

- The migration replaces a trigger function by copying its 0040 body; a transcription error is the main hazard and is covered only by PostgreSQL tests that cannot run here. The test compares the function text with 0040 apart from the one added rule, which at least runs offline.
- An installation that sets `family_alpha` and also keeps a long allow-list gets both; this is intended and tested.

## Follow-up plan: browser consent step (`t_330116a8`)

Design: the browser needs one value it cannot derive, the marked root id, so the query answer names it, only in `family_alpha` mode and only with the folder advertised. Everything else in the consent is taken from the document and the approved plan already on screen. The separate fieldset and button keep the pilot request byte-for-byte unchanged. Client-side checks only refuse earlier; the server's comparison under lock stays the guard.

| File | Change |
|---|---|
| `backend/app/filing.py` | `query`: add `local_folder_alpha` when advertised and mode is `family_alpha` |
| `backend/tests/test_filing_alpha.py` | root named in alpha mode only |
| `frontend/src/filing-api.ts` | parse `local_folder_alpha`; `requestFiling(..., alpha)` builds the consent and refuses an inexact plan |
| `frontend/src/FilingExecutionPanel.tsx` | the separate fieldset, its own state, reset with the other consents |
| `frontend/src/filing-api.test.ts` | payload, refusals, parsing |
| `frontend/browser/invoice-ux.spec.ts` | mocked-API cases (already listed in `.github/workflows/ci.yml`; `scripts/test-containers.sh` does not run this lane) |
| `docs/LOCAL_FOLDER_PILOT.md` | the browser step |
