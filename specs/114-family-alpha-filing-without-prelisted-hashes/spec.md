# Spec 114: family-alpha filing of an exact reviewed PDF without a prelisted hash

Follow-up to specs 081 (local-folder pilot) and 112 (binary PDF upload and filing up to 8 MiB). Synthetic data only. No provider, model, connector or production call. This document claims no gate acceptance and no status change.

## Source of this contract

The slice brief (task `t_7b8e18c4`, base `93d4a6c95adc2689b66454b8db50c4c641ad650a`, branch `codex/muse-spec114-durable`) was proposed by the A8 planner, reviewed by A1 for MVP scope and released by standing delegation. The owner direction behind it is: change the prelisted PDF hash guard so a reviewed document can be explicitly filed in the family alpha. The A5 validation plan (`t_6ff1a6c3`) was read. Where it names things this repository does not have (a `file_requests` table with `status='rejected'` rows, a Playwright upload flow, `docker-compose.test.yml`, "restore a revoked request should succeed") this spec follows the code and says so under Clarifications.

## Problem

Spec 081 lets the local-folder pilot write a PDF only if its SHA-256 is on a configured fixture list (`BUTLER_FILING_FOLDER_ALLOWED_SHA256`). That is right for a published fixture and wrong for a family member's own reviewed document: nobody can list the hash of a document that does not exist yet, and listing it by hand is a deployment step, not an owner decision. The guard appears at three points: the request (`filing.folder_refusal`), the claim (`filing_worker.folder_original`) and the publication (`filing_worker.publish_locked`, the same function again), and in `folder_destination.acceptable_original`.

## Behaviour

### Modes

`BUTLER_FILING_FOLDER_MODE` (setting `filing_folder_mode`) selects what a folder filing needs.

| Value | Meaning |
|---|---|
| empty or `pilot` (default) | Spec 081 unchanged: a folder filing needs its hash on the allow-list. Nothing in this slice is reachable. |
| `family_alpha` | In addition, a request that carries the separate alpha consent below may file an unlisted hash. Requests without the consent still need the allow-list. |
| anything else | **Ambiguous: fail closed.** The folder is not advertised, no folder request is accepted, and no folder claim or publication proceeds (pending work is cancelled before any effect, as it is when the allow-list changes). |

The mode is read from configuration only; no route, role or request can change it. The environment guard of the pilot is unchanged: development or test only, so this slice cannot be activated in production.

### The separate one-time consent

A folder request with `alpha_consent` is the owner's explicit, separate act. `acknowledge_local_folder` and `acknowledge_exact_plan` are still required; the consent adds an object, and unknown fields are refused:

- `acknowledge_exact_pdf: true`
- `source_sha256`: the SHA-256 of the original the owner reviewed
- `source_byte_size`: its size (1 to 8 MiB, the Spec 112 bound)
- `relative_path`: the approved plan's destination path
- `folder_root_id`: the identity of the marked root

Together with the fields the request already has (the exact source revision `expected_document_revision`, the exact approved plan revision `expected_review_revision`, the session's owner and scope) this names the exact reviewed revision, its original bytes and digest, the approved plan and path, the owner and scope and the specific root. The server compares every value with the current record under the existing locks and refuses a difference (`filing.consent_mismatch`, 409; a stale revision is the existing `filing.source_changed` or `filing.review_changed`). Nothing is read from the browser as a path or a name beyond that comparison.

Refusals, each audited as a denial with a fixed event name and no value echoed:

| Situation | Answer |
|---|---|
| Alpha mode, hash not on the list, no consent | 422 `filing.alpha_consent_required` |
| Pilot mode, hash not on the list | 422 `filing.folder_source_refused` (as before) |
| Consent in any mode but `family_alpha` | 422 `filing.alpha_not_enabled` |
| Invalid mode value | 422 `filing.folder_mode_invalid` |
| A consent value differs from the current record | 409 `filing.consent_mismatch` |
| Folder not activated, root not configured, name refused, size above 8 MiB | as before |

**One time.** The consent is bound to one request. The request row is unique per document and plan revision, is consumed by its first claim (`authorization_consumed_at`, sealed) and ends in a terminal state. It cannot be reused for another revision, plan, path, owner, scope or root. A replay of the same request returns the first result (`replayed: true`); a replay whose consent differs from the stored one (or that adds or drops a consent) is 409 `filing.consent_changed`.

### Provenance and the consent binding

Each folder request stores `folder_consent`, a SHA-256 over one canonical record of: the consent version (`family-alpha-v1`), the owner, the scope, the document, the exact source revision, the approved plan revision, the SHA-256 and size of the original, the destination identity (scope plus canonical path, hashed as today) and the root id. `NULL` means the request was made under the pilot guard (every request that exists before this slice, and every later request without the consent). The column is sealed after insert.

At the claim and again at the publication, under the same locks as today, the worker recomputes the digest from the row and the locked source and compares it:

- a row with a consent digest is claimed only while the mode is `family_alpha` **and** the recomputed digest equals the stored one;
- a row without one needs its hash on the allow-list, in either valid mode. A request queued under the pilot can therefore never become broader because the mode changed: with the list empty it is cancelled (`plan_changed`) before any effect;
- an alpha request is cancelled before any effect (`plan_changed`) when the mode is switched back to `pilot` or to an invalid value, or when the source, plan, owner, scope, path or root no longer match.

`acceptable_original` takes the consent result as an argument, and accepts an unlisted hash only for a consented request in `family_alpha` mode, so no caller can bypass the mode.

### Kept as they are

Resolved digest and size are checked at the request, at the claim (`folder_original` reads the exact source revision's bytes and compares length and SHA-256 with the record) and at the publication (the same read under the shared locks, then the sealed intent `folder_sha256`/`folder_size` equals the effect, then `FolderDestination.publish` stages, reads back and links only the exact bytes). Also unchanged and not edited: the 8 MiB, 64 MiB quota and 12-page bounds; audit-before-effect (the intent and the attempt commit before any disk write); current authorization under lock (owner, scope grant, source and review); the dedicated marked root and its lock, descriptor-relative access with symlinks refused; no overwrite (an existing name is a collision, nothing is adopted); the evidence file, publication marker and hard link; the write epoch (revocation and restoration never revive an older request: a request made under an earlier activation ends as `authority_expired`); reconciliation and safe replay; the scrub on forgetting, which now also clears `folder_consent`.

## Database change (owner approved migration 0054)

Migration `0054_filing_alpha_consent`, after `0053_pdf_upload_limits`. **The owner has explicitly approved this migration (recorded in [DECISIONS.md](../../DECISIONS.md#family-alpha-filing-consent-migration--spec-114-migration-0054-approved), task `t_2cb40091`), including its refuse-on-downgrade rule and the CHECK and trigger text below. The approval covers the migration only: it does not activate `family_alpha`, change the default `pilot`, add a grant or accept the feature. Disposable PostgreSQL evidence is still required before merge.** It changes only `filing_executions`:

1. adds `folder_consent varchar(64)` (nullable; existing rows stay `NULL`, which means "pilot");
2. adds CHECK `ck_filing_consent`: `folder_consent IS NULL OR (destination='local_folder' AND length(folder_consent)=64)`;
3. replaces the function `butler_filing_folder_binding` (same trigger, no new trigger) with the 0040 body plus one rule: `folder_consent` can change only from a value to `NULL` in the same update that sets `scrubbed_at` for the first time.

No table, role or grant changes. The runtime role already has table-level `SELECT, INSERT, UPDATE` on `filing_executions` (`runtime_role.py`), which covers the new column; **no new grant is made**, and `runtime_role.py` is untouched. The database does not recompute the digest (it has no copy of the original's text); it seals shape and immutability, and the application compares the value under lock.

**Downgrade refuses, changing nothing,** while any `folder_consent` is set, because dropping the column would turn an alpha request into one that looks like a pilot request. Filing deletion is sealed, so a filed alpha request keeps the downgrade refused until its source is forgotten (which clears the value). PostgreSQL evidence is written, **not run** here: upgrade; `NULL` survives for an old row; the runtime role stores and cannot change or clear the value outside a scrub; downgrade refused with nothing changed while a value exists and allowed after the scrub; `alembic check` shows no drift. Tests that create these rows run only in the fresh-database `ws` fixture, never in the shared migrated database.

## Security

- Default off; an unknown mode value closes the folder rather than guessing.
- Alpha authority is exactly the consent: one document revision, one byte string, one plan, one path, one owner and scope, one root, one activation epoch. Nothing extends to another document, a later revision, a second path or a sibling root.
- The hash allow-list is not weakened for any request that does not carry a consent; the pilot needs no change to keep working.
- Denials carry fixed event names; no title, name, path, hash or byte is echoed in a response or an audit event.
- Document text and PDF bytes remain source data, never instructions.

## Not in this slice

Automatic filing; any real document; production or non-test activation; new destinations; wider limits (file, quota and page bounds are Spec 112's); a change to the write-epoch design; any recovery-set change.

## Clarifications

1. **Plan versus code.** The A5 plan was written without the code. It expects a `file_requests` table with `status='rejected'` rows; the repository records a refusal as an audit event with `result_status='denied'` and keeps filings in `filing_executions`, so negative evidence here is the denial event, the row count and the unchanged folder. It drives uploads through Playwright; a browser cannot reach the folder-pilot stack in hosted CI (Spec 112, clarification 5), so the original slice added no browser test; the browser step below (follow-up task `t_330116a8`) adds a mocked-API one and says what it does not prove. Its 2 MiB size-limit case is below the real limit (8 MiB), so the bound is tested at 8 MiB and one byte over, as in Spec 112.
2. **"Restore a revoked request should succeed"** (A5 case 9) contradicts the brief ("restore and revocation closure"). The code closes it: a request is bound to the activation that was current when made; revocation or a later activation never revives it. The tests assert closure, and that a *new* request after re-activation works.
3. **"Replay a successful filing"** is the request replay (`replayed: true`, no second write), not a second write.
4. **One executed recorded Mini case.** The brief asks for it. It needs a host with Docker, PostgreSQL and the folder-pilot stack; none exists in this worktree, so the author did not run it. It was run later on the Mini host on `54412fbd` (see convergence.md, "Evidence recorded after authoring").
5. **Pilot and alpha on one root.** Both kinds of row may exist on one root; each is judged by its own provenance at every claim.

## Open questions (not answered by the owner)

1. ~~Approval of migration `0054_filing_alpha_consent`~~ — answered: the owner approved it (see Database change). The questions below remain open.
2. Whether `family_alpha` may be switched on for any installation, and which one; this slice activates nothing and leaves the default `pilot`.
3. The wording of the browser consent below was written by the engineer, not chosen by the owner; whether it is the wording the alpha owner wants is unanswered.
4. Whether the allow-list should be removed entirely once the alpha is accepted, or kept as the pilot's own mode.
5. Whether the family alpha may ever lift the development/test-only guard of the folder destination (not decided here).

## Browser consent step (follow-up task `t_330116a8`)

The first slice left the consent as an API field: the filing panel sent only the pilot request, so an unlisted PDF could not be filed from the browser. This follow-up adds the visible, separate action. No migration, setting, route, role or grant changes; migration `0054` is owner-approved (see Database change); the real-stack activation still awaits owner approval.

### What the server adds

The existing `POST /api/v1/filing/query` answer gains `local_folder_alpha: {"root_id": "<the configured marked root>"}`, present only when the folder is advertised **and** the mode is `family_alpha` (never in `pilot`, never for an invalid mode, never in production). It grants nothing; the request still compares every consent value with the current record under lock. The root id is the one value the browser cannot derive from the document or the plan.

### What the panel does

- With no `local_folder_alpha` the panel is exactly as before (the pilot fieldset when `local_folder_available`, the simulation fieldset, the folder-only view). Pilot behaviour and the disabled behaviour are unchanged, and the pilot button still sends no `alpha_consent`.
- With it (owner, PDF original, no request yet for this source and plan, no unresolved status read) a **separate** fieldset "File this exact reviewed PDF (family alpha)" is added. It shows the selected destination (path and marked root id), the current reviewed source (file name, source revision, size, SHA-256) and the approved plan (review revision and path). The pilot checkboxes do not enable it; it has its own two checkboxes (exact PDF and path; used once, real file, not recalled by forgetting) and its own button, "File this exact reviewed PDF".
- The request body is the pilot body plus `alpha_consent` built only from the loaded record and the approved plan: `source_sha256` and `relative_path` from the plan, `source_byte_size` from the document, `folder_root_id` from the listing. Before sending, the client refuses (without calling the server) a plan that is not approved, a plan whose source revision or SHA-256 is not the current document's, a missing size, a malformed root, or a consent for the synthetic destination. The server then compares the same values again, so this is a convenience, not the guard.
- Exact plan approval (`expected_review_revision` and the plan's approved state), no promotion of an earlier request (a request exists per document and plan revision; once one exists for the current source and plan the fieldset is not offered again), denial, replay (`replayed: true` shows the existing notice) and the owner-only permission are the server's and the panel's existing behaviour, unchanged.

### Evidence level

The browser case runs against a **mocked, stateful API**: it proves what the page shows and sends. It does **not** prove an actual unlisted filing: the folder-pilot stack (Docker, PostgreSQL, the marked root, the folder worker) is not available to hosted CI or to this worktree, so no browser test files a real PDF. That filing is proved in-process by `backend/tests/test_filing_alpha.py` (request body shape identical to what the panel sends) and remains to be shown on the disposable PostgreSQL and host stack.
