# Convergence: spec 114

Written after the implementation. It records what exists, what was tested at which level, and what remains. Nothing here is an acceptance, a gate decision or a claim that a PostgreSQL, browser, container or Mini test passed: those were **not run** where this was authored (no Docker, PostgreSQL or browser). Evidence from other hosts and roles is listed in the section "Evidence recorded after authoring" at the end; the tables below describe only what was run when each part was written. Base `2d9402c7890edf6c3f9a2712c8debfc6444b6217` (merge-base with origin/main; the slice brief started from `93d4a6c95adc2689b66454b8db50c4c641ad650a`), branch `codex/muse-spec114-durable`.

## Implemented

- `BUTLER_FILING_FOLDER_MODE` (`filing_folder_mode`): empty or `pilot` (default), `family_alpha`, anything else is ambiguous and closes the folder (`filing.folder_mode()` returns None; the listing does not advertise, requests are refused with `filing.folder_mode_invalid`, queued work is cancelled before any effect).
- `filing.AlphaConsent` and `Request.alpha_consent`: acknowledgement, source SHA-256, size, path and root id, unknown fields refused. Fixed refusals: `alpha_consent_required` (422), `alpha_not_enabled` (422), `consent_mismatch` (409), `consent_changed` (409 on replay).
- `filing.consent_digest`, `row_consent_digest`, `consent_authorizes`: the digest over owner, scope, document, source revision, plan revision, original SHA-256 and size, destination identity and root is stored at the request and recomputed under lock at the claim and publication (`filing_worker.folder_original`, used by both). A row without a digest needs its hash on the list in either valid mode; a row with one needs `family_alpha` and an equal digest.
- `folder_destination.acceptable_original(..., consented=False)`: an unlisted hash passes only for a consented request in `family_alpha` mode. Nothing else in the destination code (lock, evidence, marker, link, lookup, no overwrite) is edited.
- `FilingExecution.folder_consent` and `ck_filing_consent` in `models.py`; `scrub_for_document` clears the value; the requested audit event records the consent version only.
- Migration `0054_filing_alpha_consent` (column, CHECK, `butler_filing_folder_binding` replaced with the 0040 body plus one seal rule, downgrade refused while a value exists). **The owner approved this migration only** (DECISIONS.md, 18 December 2026); the approval does not cover activation, a private deployment or acceptance. No grant change is needed (the runtime role already has table-level SELECT, INSERT, UPDATE on `filing_executions`; `runtime_role.py` is untouched). Head references moved to 0054 in `test_calendar_schema.py`, `test_recovery_staging_postgres.py`, `test_needs_candidate_states_postgres.py`, `test_pdf_upload_limits_postgres.py` and `scripts/test-db-restore.sh` (edited, not run).
- `infra/core/local-folder-pilot.override.yml` passes the mode to the API and the folder worker, and the worker no longer requires a non-empty list; `docs/LOCAL_FOLDER_PILOT.md` describes the mode, the consent and how to turn it off.
- Bounds unchanged: 8 MiB file, 64 MiB owner quota, 12 pages. The consent's `source_byte_size` is capped at the same 8 MiB.

## Tested

| Level | What | Result |
|---|---|---|
| In-process (SQLite), `test_filing_alpha.py`, 54 tests | A generated unlisted synthetic PDF of 204,800 bytes (above 128 KiB) filed byte for byte to the exact path, one evidence file, replay returns the first result with no second write, the request audit names the consent version and no hash or path, the intent is committed before the first disk hook; pilot request with a listed hash unchanged; absent consent; consent in pilot mode; four ambiguous mode values (not advertised, no request); consent value mismatches (hash, size ±1, path, root id); eleven malformed consents; consent on the simulated destination; stale document and review revision; another owner and another scope; unactivated root; replay with changed or dropped consent; pilot-to-alpha replay; changed bytes after the request (cancelled, nothing written); collision with a byte-identical foreign file; second request for a filed name; wrong root; unmarked root (skipped, directory empty); revocation then activation (older request ends `authority_expired`, replay shows it, a re-approved plan with a new consent files); alpha request withdrawn when the mode goes back (even with the hash listed) or turns ambiguous; queued pilot request withdrawn when the list is retired in alpha mode, and kept when its list entry remains; row with no provenance and no list fails closed; tampered or scrubbed digest refused; cancel; forgetting before and after the pass (digest scrubbed, filed copy kept); exact 8 MiB bound and one byte over; destination gate by mode and consent; synthetic worker untouched; offline checks that the migration text restores the 0040 function exactly and adds only the one rule, and that model and migration agree on the CHECK | passed locally |
| Existing filing suites | `test_filing*.py`, `test_folder_destination.py`, `test_calendar_schema.py` (220 tests with the new file) | passed locally |
| Lint, format | `ruff check`, `ruff format --check` (432 files) | passed locally |
| Whole backend, non-integration | `pytest -m 'not integration'` through `make check`: 3,287 passed, 51 failed, 652 errors | **fails locally for reasons that predate this change**: the same 51 failures and 652 errors that spec 112 recorded on this macOS host (`recovery_set` uses Linux-only `os.O_PATH`; one `test_calendar_fetch` environment assertion). No failing or erroring test is in a filing, folder, document or schema file I touched; a clean-base run for comparison was not made. `make check` therefore stopped at the backend step, so the policy and frontend steps were run as `make policy` and `make frontend` separately |
| Repository policy | `make policy` | passed locally |
| Frontend | `make frontend` (tests and build; no frontend file changed) | passed locally |
| PostgreSQL | `integration/test_filing_alpha_postgres.py` (six tests, all in the fresh-database `ws` fixture): consented unlisted PDF filed on the runtime role with the refusals leaving denial events and no row; the runtime role cannot change or clear the sealed value and the CHECK rejects a short one; a queued pilot request is cancelled after a mode change; an alpha request is cancelled when the mode goes back; revoke then activate never revives it; migration round trip (downgrade refused with a value present and nothing changed, allowed after the scrub, function text, `alembic check`, no DELETE or TRUNCATE for the runtime role) | **written, not run** (six skipped locally for lack of PostgreSQL). The trigger text, the CHECK and the migration are therefore unproven on a real database |
| Browser (first slice) | none added | **none in this first slice**. The consent was not a browser step then; the follow-up below added mocked-API browser cases, which `.github/workflows/ci.yml` (line 138) already runs |
| Recorded Mini case | one executed case on the Mini host with the folder-pilot stack | **not run when this section was written** (no Docker, PostgreSQL or Mini in this worktree); see "Evidence recorded after authoring" |

## Not covered, and open risks

- **No PostgreSQL evidence.** The migration replaces a trigger function; the offline text test shows only that the downgrade body equals the 0040 body and the upgrade adds one rule. The real behaviour (trigger order, the scrub exception, `alembic check`, the runtime role) is for the disposable-database run.
- **Recorded Mini case and browser consent step** were missing when this section was written; both exist now (follow-up and "Evidence recorded after authoring").
- **Migration 0054 is owner-approved but not yet merged, and was not run on PostgreSQL by the author.** The code reads and writes `folder_consent`; the owner approved the migration only. Downgrade is refused by design while any alpha request is unscrubbed. A later PostgreSQL pass is recorded below.
- **The consent had no UI in the first slice**; the follow-up below adds it. Its browser wording is the engineer's, not the owner's.
- **Owner questions unanswered** (spec.md; the approval of 0054 is answered and is not on this list): whether and where `family_alpha` may be switched on; a browser consent step; the future of the list; any lifting of the development and test guard. This slice activates nothing and the default stays `pilot`.
- The A5 plan's evidence (a `file_requests` table, Playwright uploads, `docker-compose.test.yml`) does not exist in this repository and was not produced; spec.md, Clarifications, says how each case is covered instead.
- The server cannot see the marked root; "unmarked root" is a worker refusal (nothing written, row kept pending), proven in-process only.

## Follow-up `t_330116a8`: browser consent step

Implemented (see spec.md, "Browser consent step"): `local_folder_alpha` in the query answer (alpha mode only); `requestFiling(..., alpha)`; the separate "File this exact reviewed PDF (family alpha)" fieldset in `FilingExecutionPanel`; docs. No migration, setting, route or grant change.

| Level | What | Result |
|---|---|---|
| In-process backend | `test_filing_alpha.py` incl. the new root-advertising test (55 tests) | passed locally |
| Frontend unit | `npm test` (`filing-api.test.ts` new payload, refusal and parsing cases) and `npm run build` (typecheck) | passed locally (1,431 tests) |
| Browser, mocked API | `invoice-ux.spec.ts`: the consent sends exactly the reviewed record; the pilot request carries no `alpha_consent`; no alpha offer without a named root; pilot and disabled cases unchanged | **written, not run here** (the sandbox refused to start Playwright). The lane is already in the hosted CI step, so it is not skipped there; `scripts/test-containers.sh` does not run `frontend/browser` and was not changed |
| Actual unlisted filing from a browser | needs the folder-pilot stack | **not run, no harness**: neither hosted CI nor this worktree has an isolated folder harness. The server side of that filing is the in-process backend suite; the PostgreSQL suite stays not run |

Remains: owner decision on the browser wording and on activation. Nothing is accepted by this follow-up.

## Evidence recorded after authoring

These results come from other roles and hosts and were reported to the author; the author did not run them and the logs are outside this repository.

| Level | What | Result |
|---|---|---|
| Recorded Mini case | One real-stack Playwright case on the Mini host, run on head `54412fbd`: upload, review, plan approval, refusal before consent, separate exact consent, an actual worker filing, byte equality of the copy, replay writes nothing new. The run's `report.json` (kept in the handoff receipts, not in this repository) records one passed, zero skipped, zero unexpected, zero flaky, with videos and a trace; byte equality was verified by A1 | passed on `54412fbd` (an earlier head than this one; no product code changed after it, but that equivalence is for reviewers to confirm) |
| PostgreSQL | `integration/test_filing_alpha_postgres.py` and the suites that step through 0054 | reported passed by A5 at `d4ac1d8`. Whether the candidate and the runtime that was run are equivalent is for reviewers |

Not covered by either: activation of `family_alpha` anywhere, a private deployment, owner acceptance and the owner's approval of the browser wording. They stay pending. Hosted CI for this branch has not run.
