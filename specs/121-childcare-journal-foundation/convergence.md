# Foundation convergence

Keep the private journal out of source, fixtures and public evidence. Everything below uses synthetic data.

## Status of this branch

The typed one-screen slice described in [spec.md](spec.md) (section "Slice brief") is **implemented on the branch**. Hosted CI run 51324781337 at head 724b8df executed the PostgreSQL and browser tests (below); the review fixes of 24 December 2026 (task 3.16) come after that head and have been tested only on SQLite and in unit tests here. It is not merged, not deployed and not accepted; the owner has not approved the migration or grants beyond the synthetic slice. The authoritative project and register records are updated in the A6 step. Voice, the historical note, reminders, food follow-ups, product instructions and the visual summary are untouched (tasks 4–6 of [tasks.md](tasks.md)).

## Cross-check of spec, plan and tasks

Read against each other after the code was written: every route, table, grant and module named in spec.md and plan.md exists; every task 3.1–3.14 has a result below. Two things the code does differ from, or add to, the earlier text and are recorded as open questions in spec.md rather than hidden: occurrence columns on revisions (Q4) and the other-parent duplicate rule (Q1). The earlier storage.md says revisions carry "typed snapshot and provenance"; provenance is stored as `source` and `occurrence_source` columns.

## What is implemented

| Task | Result |
|---|---|
| 3.2 models | Five `care_*` tables in `app/models.py`. |
| 3.3 migration | `alembic/versions/0057_care_journal.py` on `0056_background_ocr_jobs` (re-threaded, see 3.15). Four trigger functions; refusing downgrade. |
| 3.4 grants | Five-table minimum in `app/runtime_role.py`; nothing else. Awaits owner approval beyond the synthetic slice, as stated in spec.md. |
| 3.5–3.6 pure modules | `app/care_types.py`, `app/care_proposals.py`. |
| 3.7–3.8 service and routes | `app/care_journal.py`, `app/care_routes.py`, registered in `app/main.py`. |
| 3.9 operator functions | `app/care_provisioning.py` (create journal, add member, revoke member under the shared lock). No CLI and no family procedure (Q6). |
| 3.12 frontend | `care-api.ts`, `CarePanel.tsx`, navigation entry shown only with `parents_child`, styles. |
| 3.13 browser | `frontend/e2e/care-journal.spec.ts`, `scripts/care-browser-fixtures.py`, a new fresh-stack phase in `scripts/test-containers.sh` so hosted CI runs it. |

Not built from the brief: inline editing of arbitrary detail fields inside the review (only optional follow-ups, "leave out" and per-item questions exist; values are editable after saving through a correction), hints and summary endpoints, the shared reminders area of the screen, the voice control, and the compact visual summary.

## What was tested, at which level

Run here, passing at the time of writing:

- Unit tests of the pure rules and the proposer (`tests/test_care_types.py`, `tests/test_care_proposals.py`): validation, canonical form and digest stability, lock key, occurrence rules, future-time rule, proposer behaviour in English, French and Spanish.
- SQLite route tests through the real FastAPI app and real login (`tests/test_care_journal.py`, 42 tests): exact identity and membership matrix (household, administrator, scope holder without membership, member of another journal, revoked member, missing session and CSRF, foreign origin), revocation and scope removal against an existing session, stateless draft, two-parent timeline, idempotent replay and changed-payload rejection, same/different/stale duplicate decisions, conflict review and resolutions, explicit time overriding a default time, revision conflict and history, no-change correction, timeline day in the journal timezone with date-only and unknown groups, backdated entry and latest activity, audit content and a source-level check that no other module reads the journal tables.
- Frontend unit tests of the validated client (`src/care-api.test.ts`), type-check and build.
- `ruff check`, `ruff format --check`.

**Run on hosted CI at 724b8df, not here** (run 51324781337, as recorded in the A1 review): the migration, trigger functions, privilege probes, advisory-lock behaviour and the care PostgreSQL tests in `tests/integration/test_care_journal_postgres.py` (11 care tests; 1488 integration tests passed, 0 skipped), plus the two care browser cases in the fresh-stack phase of `scripts/test-containers.sh`. The 42 route, 14 proposer and 33 type tests also passed there. I did not re-run any of this locally and the fixes of task 3.16 are after that head, so none of them has been through PostgreSQL or the browser yet.

**Not run, and still unproven:**

- PostgreSQL and browser behaviour of the task 3.16 changes (audit rows on the three review paths, the date-only future rule, the date bounds). They are covered only by SQLite route tests and unit tests (`tests/test_care_journal.py`, `tests/test_care_types.py`).
- The restore rehearsal that reconciles restored data with current identity authority; no test for it exists yet (review finding F5).
- **A complete `make check` did not finish here.** The backend step (`pytest -m 'not integration'` with coverage) was started twice and did not complete: it stalled in the existing answer-relay tests under this machine's load (those 94 tests pass alone in about a minute), and an uncovered run was stopped for the same reason. What did run: `ruff check` and `ruff format --check` (pass); the whole frontend step, `npm test` (54 files, 1474 tests) and `npm run build` (pass); the whole policy step (`make policy`, pass); and 458 backend tests from the files closest to the shared code this slice touched (models, runtime role setup, route registration, identity, migrations head, filing, notifications, calendars, jobs, leakage inventory, portability matrix, recovery) plus all the new care tests. In that selection 41 errors remain, all in `tests/test_recovery_staging.py`, which fails in its own fixture (`run_generate` returns status 1) before reaching any code of this slice; and a separate earlier run showed `tests/test_calendar_fetch.py` failing on the macOS-only environment variable `__CF_USER_TEXT_ENCODING`. Neither was compared against the base commit, so "environmental" is an assumption, not a finding. The rest of the backend suite was not run to completion.

Regressions this slice caused and fixed: `tests/test_calendar_schema.py::test_migration_is_the_single_head`, the route inventory in `tests/mvp_leakage_inventory.py` and the route-family matrix in `tests/test_history_portability_matrix.py` all had to learn the new head and the `/api/v1/care` routes (the journal is classified as credited to the care tests and as having no export, open question Q5).

## What remains

1. The A1 review of 724b8df found F1–F6; F1, F2, F3 and F6 are fixed in task 3.16, and F4 and F5 remain (see above). A review of the 3.16 delta is still to be done.
2. The restoration rehearsal (F5) before family activation.
3. Owner decisions on the open questions Q1–Q8 in spec.md, in particular Q3 (the `parents_child` revocation race needs a function grant outside the reviewed five-table set) and Q4.
4. Validate the head that includes task 3.16 on hosted CI or disposable PostgreSQL: care PostgreSQL tests, migration round trip 0056 ↔ 0057 and the browser run.
5. Records in the authoritative documents are updated in the A6 step.
6. A review of the task 3.17 proposer delta, owner answers on Q2b, and a look at the new questions on the real review screen (no browser test covers them yet).

## Reconciliation after β (task 3.15)

Merged main `423f0ec5e4a498d6c11c9b73911c63f605a3326a` (contains migration 0056, PR #167) into this branch. Nine files conflicted; all were head pins except `app/models.py`, where both sides appended models (`OcrJob` and the five `care_*` models) and both were kept. The revision file was renamed to `0057_care_journal.py` with `down_revision = "0056_background_ocr_jobs"`; the schema, grants (`app/runtime_role.py`), parent-only access and the existing β settings, seals and guards are unchanged. The head pins now name `0057_care_journal` in `tests/test_calendar_schema.py`, `test_filing_alpha_postgres.py`, `test_filing_original_postgres.py`, `test_recovery_staging_postgres.py`, `test_needs_candidate_states_postgres.py`, `test_pdf_upload_limits_postgres.py`, `test_ocr_jobs_postgres.py`, `test_care_journal_postgres.py` (whose downgrade target is now 0056), `test_care_types.py`, `scripts/test-db-restore.sh` and `scripts/original-filing-browser/run.sh`.

Tested at which level: see the handoff for the commands run. PostgreSQL and browser tests were not run here; hosted run 51324781337 at 724b8df ran them, including the round trip 0056 ↔ 0057.

## Review fixes (task 3.16)

| Finding | Result |
|---|---|
| F1 | `care.confirm_review_read`, `care.confirm_replayed` and `care.revision_conflict_read` audit events, ids only, same transaction. Tests: one per confirm 409 code, replay, revision conflict, and an audit write failure that returns 503 with no content and no stored rows (SQLite route tests). |
| F2 | A date-only occurrence after today in the journal timezone is refused for every type except appointment, on confirm and correction. Tests at route and pure level, including the timezone edge. |
| F6 | Occurrence instants and dates and the timeline day are bounded to 2000-01-01 through 2100-12-31; extreme values are 422. Tests at route and pure level. |
| F3 | Stale statements corrected here, in the 0057 docstring, the spec and the PostgreSQL test header. |

Not done from the review at that time: F4 (clearing a wrong value, voiding an entry, adding an omitted value; now task 3.18 below), F5 (restored-backup revocation test) and the Q3 follow-up remain open.

## Proposer review items C1, C2, C3, C7, C8 (task 3.17)

Source: the owner's handoff of 24 December 2026, items C1, C2, C3, C7 and C8 only (the text proposer in `app/care_proposals.py`). C4, C5, C6, C9, C10 and C11 were not part of this task and are untouched.

| Item | Reproduced at c1fd4d7 | Result |
|---|---|---|
| C1 relative days, "ago", dates | Yes: every example in the handoff failed as described, in new tests | `hier biberon 90 ml` and `le 20/12 vaccin` are date-only on the right day; `2 hours ago`, `il y a 2 heures`, `hace 2 horas` are exact; unparsed time words, conflicting times, impossible dates, ambiguous `03/04` and future dates ask; the same in English, French and Spanish |
| C2 negation | Yes | A negated fragment is never `clear`; "observation" first |
| C3 durations | Yes (`1 h 30 min` gave 30, `2 heures 15 minutes` gave 15, `1h30` lost it) | Hours and minutes combine; a number nothing used is shown as "Not understood" |
| C7 unknown medicine | Yes | Unmatched text offers all 13 types; 12 brand names added |
| C8 unitless temperature | Yes | 30–45 proposed as °C with a confirmation; otherwise asks for value and unit |

Tested at which level (run here): 91 unit tests in `tests/test_care_proposals.py` (72 of the new or changed ones failed before the fix, all pass after), plus `tests/test_care_journal.py` (SQLite route tests through the real app, draft endpoint included) and `tests/test_care_types.py`: 189 passed together. `ruff check` and `ruff format` on the two touched Python files pass. `make policy` passes. A full `make check` did not finish here: its backend step stalled in the answer-relay tests as in task 3.16 and was stopped. Instead the backend suite was run without `tests/test_answer_model_relay.py`, `tests/test_recovery_staging.py` and `tests/test_calendar_fetch.py`: 3762 passed, 50 failed and 611 errors, all of them in `tests/test_recovery*.py` (recovery-set fixtures), none in any care, proposer or route test. I did not compare those recovery results against the base commit, so calling them environmental is an assumption. The frontend step was not run because no frontend file changed.

Not run: PostgreSQL tests and browser tests (they do not run here). No migration, grant, route, frontend file or browser test changed, so neither level is affected by this fix in a way I could test; the frontend renders the new questions only through the two question shapes it already had, and I did not open the review screen to look at them. The new wording and the use of `choose_occurrence` for "not understood" and unit confirmation have therefore not been seen by a person.

Behaviour changes a reviewer should know: part-of-day words (`night`, `ce matin`, `esta noche`, and similar) and any unused number now ask instead of being saved as "now" or ignored, so some sentences that used to be `clear` now need one tap; "ate 2 apples" is one of them. These choices are listed as open question Q2b in spec.md; the owner has not answered them. Items still open from the handoff are listed in the owner's handoff, not here.

## Void and explicit clearing (task 3.18, handoff item C4, review finding F4)

Source: the owner's handoff of 24 December 2026, item C4 only. Base c2d889f.

What is implemented: a `typed_void` revision with a reason (`POST /entries/{id}/void`); voided entries leave the day groups, "latest", duplicate search and `/read` but stay in `/history` for both parents and in a separate `voided` list on the timeline; `correct` accepts `clear_values` and `clear_note`; the phone panel shows every correctable field of the type (so a missing value can be added and a value or the note cleared by emptying it), a void form with a required reason, and a read-only voided view with its history. Migration 0057 was edited in place (no new number): `typed_void` in the source CHECK and three rules in `butler_care_revision_guard`. **No grant changed.**

| Item | Reproduced at c2d889f | Result |
|---|---|---|
| Void with a reason | Yes: no route (the new route tests failed) | Done at route, database-rule and phone level, tested as below |
| Clear a value or note | Yes: `clear_values` and `clear_note` were refused as unknown fields, so a value could not be removed | Done |
| Add a missing value | **No at the API**: `values` already merged a new field (the new API test passed at the starting commit). **Yes on the phone screen**, which only offered fields that already had a value | Phone form lists all fields of the type; no API change was needed for this part |

Owner decisions needed: approve the two constraint changes to 0057 (list in spec.md, "Database and grants") and answer Q9 (who may void, mandatory reason, no un-void, export and erasure of voided data). Nothing else about migrations or grants changed.

Tested at which level:

- Run here, passing: `tests/test_care_journal.py`, `tests/test_care_types.py` and `tests/test_care_proposals.py` together, 201 passed (SQLite route tests through the real app and login: void hides from timeline, latest, duplicates and read yet stays in history for both parents; void needs a reason of 1 to 200 characters and a current revision, takes no later revision, a second void or a correction is 409 `entry_voided`; clearing a value and the note, adding a missing value, six refused clear requests, a required value that cannot be cleared; audit rows hold ids and the revision only). Frontend `npm test` (client parsing, `diffValues`, `voidEntry`) and `npm run typecheck`. `ruff check` and `ruff format`.
- Written, **not run here**: `tests/integration/test_care_journal_postgres.py::test_the_database_guards_void_revisions_and_the_routes_void_on_the_runtime_role` (each trigger rule and the closed source list on a fresh disposable database as the table owner, then void, history and duplicate checks through the routes as the restricted runtime role, with no void reason in audit); `frontend/e2e/care-journal.spec.ts` case "a mistaken medicine entry is corrected, voided on the phone screen and both parents see the void in its history" (390 px viewport, two parents in separate sessions) and the stricter `scripts/care-browser-fixtures.py` check. The browser case is in the file that `scripts/test-containers.sh` already runs with `BUTLER_CARE_BROWSER_TESTS=1`, so hosted CI will run it; I did not change the script. PostgreSQL and browser tests do not run on this machine.
- The PL/pgSQL rules were checked by reading only. Until hosted CI or a disposable PostgreSQL runs them, they are unproven, as is the migration round trip 0056 ↔ 0057 with the edited text.

Not changed or still open: voided entries are not exported or erased (Q5, Q9); a voided entry does not appear in a replayed confirmation's `entries` (the receipt still lists its id); lists such as `foods` still cannot be edited on the phone; the date field of the correction form is item C5 and was not touched; F5 and Q3 are open.

## Day correction, same-parent medicine, last happened, truncation (task 3.19, handoff items C5, C9, C10, C11)

Source: the owner's handoff of 24 December 2026, items C5, C10 and C11, plus C9 with the window the owner decided the same day (same parent, same medicine, 4 hours; the other-parent rule stays at 30 minutes). Base de2ecb1. Spec items 19 to 23 describe the behaviour.

| Item | Reproduced at de2ecb1 | Result |
|---|---|---|
| C5 date in the correction form, time in review | **By reading and by missing capability, not by a browser run.** The correction form had no date box and showed a time box only for exact entries; the review step had no time box. The API already accepted a full date and time, so there is no API test that fails. The new vitest tests for the two helpers fail at the starting commit because the helpers do not exist | Date and Time boxes in the correction form for every precision and in the review step; rules in spec item 19 |
| C9 same parent, same medicine | Yes: 8 route tests failed (a repeat within 4 hours, a missing name on either side, the closest candidate, the draft, the window measured on the occurrence); the cases "after 4 hours" and "another medicine" passed at the start, as intended | `confirm` and `draft` ask; the parent can still save a separate dose or merge; other-parent window unchanged at 30 minutes |
| C10 latest means last happened | Yes: a late entry typed last replaced the real last event; `latest_by_type` did not exist | `latest` is the live entry that happened last; `latest_by_type` per type |
| C11 truncation | Yes: no `truncated` field when a list hit its limit (tested with the limit lowered to 2 and 3) | `truncated` per list, shown on the phone screen |

Tested at which level:

- Run here, passing: `tests/test_care_journal.py`, `tests/test_care_types.py` and `tests/test_care_proposals.py` together, 217 passed (SQLite route tests through the real app and login). `ruff check` and `ruff format --check` on `backend/app` and `backend/tests`. Frontend `npm test` (1500 tests, 55 files) and `npm run typecheck`. Results of `make check` are in the handoff, not here.
- Written, **not run here**: the PostgreSQL assertions added to `test_two_parents_save_review_duplicates_and_idempotent_retries_on_the_runtime_role` (per-type latest and truncation flags) and to `test_the_database_guards_void_revisions_and_the_routes_void_on_the_runtime_role` (the same parent is asked on a repeat within 4 hours). They run in the fresh-database `ws` fixture and create no record the shared migrated database would keep. The Playwright case "the day is set in review and corrected afterwards, and a repeated medicine asks the same parent" in `frontend/e2e/care-journal.spec.ts`, which is already switched on by `scripts/test-containers.sh`; a changed assertion in the first case now expects "Last of each kind". Neither level ran here.
- Not tested at any level: the `date_only` and `unknown` paths of the correction form on a phone (only the pure helper is tested), the wording of the new duplicate question seen by a person, and the visible truncation note with real data (the route tests lower the limit; the phone note was not rendered).
- The distinct-types query and the per-type ordered reads in `last_happened` use no dialect-specific SQL but have only run on SQLite.

Behaviour a reviewer should know:

- The same parent's own earlier entry is now a "likely duplicate" for medicine; choosing "same entry" merges into it as a `typed_merge` revision, exactly as for the other parent.
- A medicine entry without a name asks on any other medicine entry of the same parent within 4 hours, because the name is missing. This is the owner's rule; it will ask often when names are not typed.
- `latest` no longer includes unknown-time entries, future appointments or entries with only a future date. A journal whose only entries are unknown-time shows "No entry yet" under Latest entry (they still appear in the "Time unknown" list).
- `truncated` keeps the earliest 200 of a day, so the newest are the ones cut; the note says so.

Owner decisions needed: whether the 4-hour rule should apply to other types or to date-only medicine (open in Q1); whether the cut should keep the newest rather than the earliest entries; the wording of the new question, if the owner wants different words. This task changes no migration or grant. The migration and grant questions of the C4 task, Q3, Q5 and Q9, F5 and the real-data gates are as before.

## Family scope and operator command (task 3.20, handoff item C6)

Source: the owner's handoff of 24 December 2026, item C6. Base 90a1c3b. Spec item 24 describes the behaviour; Q6 stays open.

| Item | Reproduced at 90a1c3b | Result |
|---|---|---|
| `parents_child` refused on the family installation | Yes: `FAMILY_SCOPES` lacked it, and an existing PostgreSQL test even asserted the refusal | Accepted for `create-user` and `grant-scope`; `finance_private` and member scopes still refused |
| No command line for journals | Yes: `app.care_provisioning` had no `main`; 26 of the 28 new SQLite tests failed (the two that passed guard the scopes that must stay refused) | `python -m app.care_provisioning` with `create-journal`, `add-member`, `revoke-member`, `list` and the `app.manage` guards |

Tested at which level:

- Run here, passing: `tests/test_care_provisioning_cli.py` and `tests/test_care_journal.py` together, 113 passed (SQLite): the full create/add/list/revoke cycle with audit events, refusals that write nothing (unknown timezone, unknown journal, no active membership, account without `parents_child`, unknown account, second membership, second revocation, no reactivation), environment mismatch, staging/production/unknown environments, `--database` outside `family_alpha`, and, for every action on `family_alpha`, missing database, a database that differs from the configured one, and a non-PostgreSQL connection refused before any write. `ruff check` and `ruff format --check` on `backend`. The existing SQLite test `tests/test_manage_family.py` expected `parents_child` to be refused; it now expects it accepted and keeps `parents_child` plus `finance_private` refused (found by the full unit run, fixed afterwards). The full non-integration backend run on this Mac ended with failures only in the nine files of the known Mac host baseline (calendar fetch, recovery set, recovery staging) apart from that one test, which was then fixed and re-run; the whole suite was not re-run after the fix.
- Written, **not run here**: `tests/integration/test_care_provisioning_family_postgres.py` (owner connection performs and audits the cycle with environment `family_alpha`; the runtime role and a login that does not own `users` are refused; wrong, missing and elsewhere database; staging and production) and the added case in `test_manage_family_postgres.py` (`parents_child` accepted). Both use the fresh-database `ws` fixture only, because journals, memberships and audit rows can never be deleted. The table-owner guard is `manage.require_owner_connection`, reused unchanged; it has only been exercised by the earlier spec 118 PostgreSQL tests.
- Not run at all: the command through the migration container, and any run against the family installation. It was not activated or touched; it ran on SQLite test stores only.

Not changed or still open: who runs the command on the family installation, with which account and runbook, and when (Q6); the real parent accounts; migration `0057` and its grants, which still await owner approval. No schema, grant, route or dependency change was made. `list` prints the account names and ids of members, which is operator data, not journal content.

## Refused, forgotten, weekday and worded-duration gaps (task 3.21, handoff items C1, C2, C3 second pass)

Source: A1Claude's second probe of c2d889f. Starting commit b524d08. Spec item 25 describes the behaviour.

| Probe wording | Reproduced | Result |
|---|---|---|
| refused, missed, forgot (EN, FR, ES), spat out or vomited a dose or feed | Yes: the new tests failed at the starting commit (62 of 154 in the file failed in total) | Asks, observation first, no type chosen |
| weekday (`lundi vaccin`) | Yes: saved as now | Resolves to the most recent past day and asks; ambiguous, next, appointment and conflicting cases show "Not understood" |
| `une heure et demie`, `hora y media` | Yes: duration dropped, status clear | Read as 90 minutes; unreadable hour words are shown as not understood |

Tested at which level:

- Run here, passing: `tests/test_care_proposals.py`, `tests/test_care_journal.py`, `tests/test_care_types.py` and `tests/test_care_provisioning_cli.py` with `--allow-unix-socket`, 308 passed (unit level for the proposer; SQLite route tests for the rest, unchanged). `ruff check` and `ruff format --check` on `backend/app` and `backend/tests`. Results of `make check` are in the handoff.
- Not run: PostgreSQL and browser tests (no code they cover changed). A1Claude's probe script was not re-run against this commit; the wordings from the brief are covered by the new unit tests, but a fresh probe with other wording may still find gaps.

Behaviour a reviewer should know:

- Every weekday item asks, even when the most recent day is almost certainly right; this is the "prefer asking" rule. The same weekday as today offers today and a week ago.
- `skipped`, `missed`, `saut*` and similar words make any fragment containing them ask, including ones that are not about a dose ("missed her nap").
- A weekday for an appointment is not resolved (it may be ahead); it shows as not understood.
- "Ago" with number words (`hace una hora`) is shown as not understood, not read.

Open: the vocabulary is a small list (Q2); the owner has not answered how much more wording to cover. No migration, grant or schema change; nothing here needs owner approval beyond the existing open questions.

## Silent wrong duration and lost time in the journal reader (task 3.22, defects D1 and D2)

Source: A1Claude's probe of 2a2b67a (now = Thursday 24 December 2026, 15:30 Europe/Paris). Starting commit 2a2b67a. Spec item 26 describes the behaviour.

| Defect | Reproduced | Result |
|---|---|---|
| D1: `three quarters of an hour`, `a quarter of an hour`, `an hour and three quarters`, `one hour forty`, `dormi une heure quarante`, `1h moins le quart`, `less than an hour`, `almost an hour` all read as 60 minutes and clear | Yes: 52 of the 60 tests then in the new file failed at 2a2b67a (the 8 that passed are plain durations that must stay clear) | Quarter forms (EN, FR, ES) are read exactly (15, 45, 105, or the hours less a quarter); every other duration with a quantity word or number beside it is not read and is shown as "Not understood" |
| D2: with a type question, `occurrence` was a bare "now" and the time was never read, so `on a oublié le doliprane hier soir` and `didn't give the ibuprofen yesterday at 9am` became "now" once a type was chosen | Yes (same file) | A clear time is carried in `occurrence`; a time that needs a question or was not understood goes in the new `when_question`, and the review item is not ready until it is answered |
| Found on the way: `wet diaper today` (also `hoy`, `aujourd'hui`) raised `KeyError` in `read_when`, so the draft route would have failed | Yes, at 2a2b67a with the proposer alone | Fixed; `today` alone means now |

Tested at which level:

- Run here, passing: `tests/test_care_proposals_duration_time.py` (new), `tests/test_care_proposals.py`, `tests/test_care_journal.py` and `tests/test_care_types.py` together, 344 passed before the last test was added to the new file (unit level for the proposer; SQLite route tests for the draft route, unchanged). `ruff check` and `ruff format` on `backend/app` and `backend/tests`. `make frontend` (`npm ci`, vitest, `tsc -b`, vite build): 56 test files, 1506 tests passed, including `src/care-review.test.ts` (item state: the carried time survives the type choice, the item is not ready while the time question is open, answering by button or by typing a time closes it, parsing of `when_question`). Results of `make check` are in the handoff.
- Frontend failing-first: the vitest file was written before `care-review.ts` existed, but I could not run it until the code existed, so a red run of the frontend test was not observed; the backend tests were observed failing.
- Not run: PostgreSQL and browser tests. No browser test was added or changed, so `scripts/test-containers.sh` is unchanged; the review screen's new time question is covered only by the pure state tests, not by rendering it in a browser. A1Claude's probe script was not re-run; the sentences in the brief are covered by the new tests, together with sentences of my own.

Behaviour a reviewer should know:

- The guard is wide on purpose: any `of`, `and`, `or`, `to`, `less`, `more`, `almost`, `about`, number or number word directly beside a duration makes it ask. `slept two hours of sleep` and `slept an hour and ten minutes` ask though a person reads them. `an hour and ten minutes` and `one hour forty` could be read exactly; they are not (open for the owner).
- A type question now also asks about unclear time words, so `forgot the vitamin D yesterday evening` shows two questions (type and time). Over-asking was preferred to a silent "now".
- A time question that does not fit the type finally chosen (an appointment after `monday`, or "Yesterday at that time" for an appointment) is still shown; the parent corrects it with the date and time boxes, which also count as answering.
- Typing a date or time in the two boxes closes an open time question, even if the typed value is the one that was proposed.
- `CarePanel.tsx` lost its local `Item`, `toItem` and `ready`; they live in `care-review.ts` with the same logic plus `whenOpen`.

Open: the vocabulary and the guard are small deterministic lists (Q2); the owner has not answered which wordings must be read exactly rather than asked. No migration, grant or schema change; migration 0057 and its grants are untouched and still await owner approval.

## Clock minutes with am/pm, day-parts and the unread sleep length (task 3.23, defect F1)

Source: A4's finding F1, reproduced by A1Claude at 2a2b67a, plus A1Claude's run at 47c1958 for the sleep question. Starting commit 47c1958. Spec item 27 describes the behaviour.

| Defect | Reproduced | Result |
|---|---|---|
| F1: `gave paracetamol 5 ml yesterday at 7:30 pm` clear at 07:30; `12:15 am` read as midday | Yes: 121 of the 133 tests in the new file failed at 47c1958 (the 12 passing are controls) | Minutes with am/pm are read in every spelling, 12 am is 00 and 12 pm is 12, an impossible one asks |
| A day-part beside a clock was left as an unread word | Yes (same file) | Applied when it agrees with the clock, asked when not; `last night` and `la nuit dernière` always ask |
| An unread sleep length asked `When did this happen?` | Yes (same file) | Asks for the length: "Save without the length" and a `duration_min` follow-up |

Tested at which level:

- Run here, passing: `tests/test_care_proposals_clock.py` (new), `tests/test_care_proposals.py`, `tests/test_care_proposals_duration_time.py` and `tests/test_care_types.py` (unit level for the proposer), and `tests/test_care_journal.py` plus `tests/test_care_provisioning_cli.py` with `--allow-unix-socket` (SQLite route tests, unchanged). `ruff check` and `ruff format` on `backend/app` and `backend/tests`. Results of `make check` are in the handoff.
- Not run: PostgreSQL and browser tests (no code they cover changed; no browser test was added, so `scripts/test-containers.sh` is unchanged). The review screen was not rendered: the length question reuses the existing question and follow-up display. A1Claude's probe script was not re-run.

Behaviour a reviewer should know:

- The 24 unread-length sentences in `test_care_proposals_duration_time.py` still pass: the prompt still starts with "Not understood"; only the rest of the question changed.
- A day-part word anywhere in the same fragment as a clock time is applied to it; two different day-parts in one fragment ask.
- A time such as `7:30 du soir` without am/pm is read as 19:30.

Open: the vocabulary is a small deterministic list (Q2); whether `one hour forty` should be read as 100 minutes is still the owner's decision. No migration, grant or schema change; migration 0057 and its grants are untouched and still await owner approval.

## Two failed browser tests of hosted run 51736098751 (task 3.24)

Source: the hosted run at d538a88: `care-journal.spec.ts` 2 failed, 2 passed. Spec item 28 describes the behaviour.

| Failure | Cause | Result |
|---|---|---|
| Browser test 2, line 172: `not.toContainText("ml")` | Test mistake: the unit menu always lists `ml` (see the received text in the log). | Now asserts the amount and unit fields are empty and the name is kept, after "revision 3". |
| Browser test 3, line 227: no `Save confirmed entries (1)` button | Read in the code, not reproduced: test 1 leaves another parent's diaper near now, so "Wet diaper" came back with `possible_duplicate`; `editWhen`/`answerWhen` kept that candidate after the date moved, so the item was never ready. | `editWhen` and `answerWhen` drop candidate, decision, resolutions and conflicts. |

Other steps of browser tests 2 and 3, read for the same two mistakes: no other negative text assertion depends on a menu or label that is always present (lines 82, 85, 184, 193, 195 look at lists or groups that hold only entries or the question). `find_candidate` compares the creator of an entry, so "Bottle 77 ml" is not offered test 1's feeding (created by the same parent, and only medicine is asked for the same parent), and the medicine steps match the rule they assert (the first save sees only a voided medicine). This was read, not run.

Tested at which level:

- Frontend unit test `moving the date or time drops a duplicate question that no longer applies`. The first version built its stored entry without the fields the response parser requires (`journal_id`, `note`, `entered_at`, `updated_at`, `actor`, `contributors`, `void_reason`, and `on` and `source` in the occurrence), so it failed on "Invalid journal response" before testing anything; that was a test mistake and is fixed. Run against the old `care-review.ts` (from d538a88) it fails because the candidate is still set after `editWhen`; run against the fix it passes. This confirms the cause in the app code. The hosted browser failure itself was not reproduced.
- `make frontend` (frontend tests 1507 passed, type-check and build) and `make policy` pass here.
- Backend, run here: `test_the_server_asks_again_for_a_time_near_an_entry_even_after_the_client_moved_the_entry` (SQLite route level) passes together with `test_the_second_parents_likely_duplicate_asks_and_stores_nothing_until_decided`. It shows 409 `decision_required`, one entry and one receipt stored, then a save at a far time.
- `make check`: backend `ruff` check passed; `ruff format --check` first failed on my new backend test (formatting only, fixed). The care backend tests pass (436 passed across the four care test files). The full backend pytest run on this Mac still fails in `test_calendar_fetch.py` (the child process sees the macOS variable `__CF_USER_TEXT_ENCODING`) and in the recovery-set generation tests (`internal_error`); those files are untouched by this slice, and I did not investigate the recovery-set cause further, so `make check` as a whole did not pass here.
- Not run: browser and PostgreSQL tests (A1Claude runs the browser tests). `scripts/test-containers.sh` already runs `care-journal.spec.ts`; no browser test was added.

Open: a parent who moves the time back beside the other entry is asked by the server at save, not before. No migration, grant or schema change; migration 0057 and its grants are untouched and still await owner approval.

## Correction of 28 December 2026: migration 0057 approval

The statements above that migration 0057 and its grants "still await owner approval" were true when written and are left as they are. They are superseded: the owner approved migration `0057_care_journal` on 25 December 2026 ("Yes, I approve migration 0057") for the head reviewed at `d729bb4`, for merging into main with PR #168. The text on main (`e5e3113`) is identical to `d729bb4`. The approval does not cover switching the journal on for the family, real family data, migration `r122` of PR #169 or any later change to 0057. See [DECISIONS.md](../../DECISIONS.md#spec-121-migration-0057-approved-for-merge--25-december-2026).
