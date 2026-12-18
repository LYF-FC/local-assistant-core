# Convergence: spec 113

Written after the implementation. It records what exists, what was tested at which level, and what remains. Nothing here is an acceptance and nothing here says the pinned Qwen4 model works.

## Implemented (branch `codex/muse-spec113-durable`, on `main` at `2ffa7a4`; client deadline and parser correction added after the integration review of head `50c4319`)

- `app/local_answer_transport.py`: `invoice_trial()` (the single validator), `chat_payload(..., trial)`, `select_passages(..., trial)` and `main()` accepting `trial` for the invoice task only.
- `app/config.py`: `invoice_draft_think`, `invoice_draft_keep_alive_seconds`, `invoice_draft_deadline_seconds`; blank is unset; invalid values fail settings validation.
- `app/answer_adapter.py`: invoice profile carries the validated options; parent kill timeout equals the validated deadline; the answers profile is unchanged.
- `app/invoice_model_relay.py`: options read from the relay's own environment (invalid means no start), request rebuilt with them, upstream deadline follows them.
- `infra/core/invoice-drafts.override.yml`, `scripts/check_repository.py` (reviewed pin) and `infra/core/README.md`: three pass-through variables.
- Correction 1, client deadline: `frontend/src/invoice-draft.ts` `localDraftDeadlineMs()` / `localDraftSetup()` replace the fixed 20 s. The browser deadline is the server deadline plus 8 s, from the build argument `VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS` (`frontend/Dockerfile`, Compose `web` build argument, reviewed pin in `scripts/check_repository.py`, `infra/core/README.md`). Unset, blank or invalid keeps 20 s; 12 s gives 20 s, 45 s gives 53 s (inside the 60 s preparation lifetime). The browser does not read the server setting; the two must be set to the same value by the operator. The screen's own abort and manual-fallback code is unchanged; the sample drafter (10 s) is unchanged.
- Correction 2, option parsing: `invoice_option()` in `app/local_answer_transport.py` is the one parser for API settings (`config.py`) and relay environment. `think` is exactly lowercase `false`; seconds are one to four ASCII digits. The API no longer takes `0`, `off`, `1.0`, `1e1` and similar; the relay no longer takes `False`/`FALSE`.
- `specs/113-bounded-qwen4-invoice-drafting/` spec, plan, tasks and this file.
- Unset options give a byte-identical spec 082 request and a 12-second deadline (existing tests unchanged and passing).

## Tested

| Level | What | Result |
|---|---|---|
| Backend unit (SQLite or none, socket on loopback) | New `tests/test_invoice_trial_options.py` (70 cases): defaults and blank values; invalid options at validator, payload builder, relay constructor, settings and relay start-up; only-false `think`; request differs only in `think` and `keep_alive`; parent kill deadline and child stdin; answers task cannot carry options; transport read limit above 12 s with a trial; timeout, malformed, refusal, truncated and tool-call output give `unavailable` with no selection; non-pinned, drifted or unreachable runtime never receives generation; relay refuses mismatched `think` and `keep_alive` (relay opted in or not); relay deadline; one generation slot; grounding refuses references outside the saved candidates | 70 passed |
| Backend related suites | `test_invoice_model_relay.py`, `test_answer_adapter.py`, `test_invoice_draft.py`, `test_invoice_draft_api.py`, `test_repository_compose_tags.py` plus the new file | 256 passed |
| Lint and policy | `ruff check`, `ruff format --check`, `scripts/check_repository.py`, `scripts/test_ci_scope.py`, `make policy` | passed |
| `make check` as a whole | backend step | **failed locally**, see below; the frontend step after it did not run |

### `make check` failures not caused by this change

The backend step ended with 51 failed and 652 errors out of the non-integration suite. They are in `test_recovery_set_*.py`, `test_recovery_staging.py` (the recovery tool answers `internal_error` in this macOS environment) and one in `test_calendar_fetch.py` (the child sees the macOS variable `__CF_USER_TEXT_ENCODING`). None of these modules use the changed code. I did not run them on an unmodified checkout, so "not caused by this change" rests on that reasoning and on the failing assertions, not on a baseline run. Because `make` stopped there, I ran its remaining backend commands (ruff, repository check, CI scope test) and `make policy` by hand; the frontend step was not run, and no frontend file changed.

| Backend unit, correction 2 | `test_invoice_trial_options.py` gained cases that the API settings and the relay refuse the same lax `think` and seconds forms and accept the same padded forms | run, see record below |
| Frontend unit, correction 1 | `invoice-draft.test.ts`: unset keeps 20 s, 12/30/45 give 20/38/53 s, every setting outlives its server deadline and stays under 60 s, invalid values keep 20 s; with fake timers a 30 s draft is aborted at the legacy deadline, applies when 45 s is configured, and is aborted again at 53 s (manual review stays). This reproduces the screen's timer in the test; it does not render `InvoiceOneScreen` | run, see record below |

### Run record for the two corrections

- `pytest` on `test_invoice_trial_options.py`, `test_invoice_model_relay.py`, `test_answer_adapter.py`, `test_invoice_draft.py`, `test_invoice_draft_api.py`, `test_repository_compose_tags.py`: 259 passed, 31 errors. The errors are all in `test_invoice_draft_api.py` fixtures (the socket guard blocks a unix socket in this environment); I did not run that file on an unmodified checkout.
- `make backend`: ruff check and format passed; pytest ended with 51 failed and 652 errors, the same counts as before the corrections (recovery and calendar tests, see below), so the new tests are not among them. Not baselined.
- `make frontend` (without a fresh `npm ci`, via `make frontend policy`): all frontend tests and the build passed (1419 tests), and `make policy` passed.
- `make check` as one command therefore still fails at its backend step for the unbaselined reasons below; hosted CI is needed to confirm them.

## Not run

- PostgreSQL tests: not run here. No schema, migration or database change, and no new sealed record.
- Browser tests: none added or changed, so nothing to switch on in `scripts/test-containers.sh`; none run. The component's timer and abort path in `InvoiceOneScreen.tsx` is unchanged and is covered by the existing browser specs, which were not run here. A real build with `VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS` set was not done.
- Any real model: no pinned Qwen4, Ollama or Mini was contacted. The cold and warm trial (spec.md, "Trial protocol") belongs to A5 and is not done. Effective options as seen by the runtime, residency, timings and peak memory are unmeasured.
- The relay inside Docker, and the Compose files with real variables: only the static repository check ran.

## Remains

- A5's cold and warm run on the isolated Mini candidate; a timeout there is a recorded failure.
- The open questions in spec.md, none answered by the owner.
- Status, decision and register records are updated in the A6 step.
- In-app exact-citation evaluation of Qwen4 is a separate slice. No alpha acceptance follows.
