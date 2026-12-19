# Convergence: spec 116

Base `74df659`. Branch engineering only. Nothing here is merged, accepted, enabled or run against a real model. Status records (`PROJECT_MASTER.md`, `docs/FEATURE_*`, ROADMAP and similar) are updated in the A6 step.

## Implemented

| Spec item | Where |
|---|---|
| Answers relay (own network, name, switch, pin, options, slot; Qwen4-only start; exact request rebuild) | `backend/app/answer_model_relay.py`, `infra/core/answers-local.override.yml` |
| Relay address per task, per-task option bounds, answers trial in transport | `backend/app/local_answer_transport.py` |
| Answers-only settings and relay address validation | `backend/app/config.py` |
| Fifth configuration element, `trial` to the child only when set | `backend/app/answer_adapter.py` |
| Policy pinning the second profile file | `scripts/check_repository.py` |
| Harness for A5 (written, not run) | `scripts/answers-local-trial.sh`, `scripts/answers-local-trial.py`, `frontend/e2e/answers-local-qwen.spec.ts` |
| Documentation | `docs/DOCUMENT_ANSWERS.md`, `infra/core/README.md`, this folder |

Unchanged: route and response contract, statuses, scopes, ranking, byte budgets, `validate_selection`, audit, the invoice relay and invoice drafting, every migration and grant. No database change; nothing awaits owner approval on a database account. The topology, pin and residency decisions await the owner (spec.md open questions); nothing is enabled by default.

## Tested, and at which level

Run on macOS with SQLite test databases, loopback socket fixtures and a fake API:

- `ruff check` and `ruff format --check` on `backend` and `pdf-worker`: clean.
- New and changed: `test_answer_model_relay.py` (live relay against a loopback "host"), `test_answer_trial_options.py` (settings, adapter, transport, route cases `answered`/`unavailable`/`insufficient`/`invalid_answer`, 409 on changed options), `test_invoice_trial_options.py` (two assertions whose meaning changed), `test_repository_compose_tags.py` (policy), all passing; the existing answer, retrieval, isolation and invoice relay suites pass unchanged.
- Whole backend `pytest -m 'not integration'`: 3483 passed, 51 failed, 652 errors. The failures and errors are in `test_recovery_set_*`, `test_recovery_staging` and one in `test_calendar_fetch` (macOS-only `__CF_USER_TEXT_ENCODING`), the same counts the spec 115 convergence recorded; I did not run the base commit, so "not caused by this change" rests on those files being untouched and on the identical counts.
- `scripts/check_repository.py`, `test_ci_scope.py`, `test_mvp01_owner.py`, `test_answers_local_trial.py`, `test_mvp01_isolated_preflight.py`, cobrain, readiness and recording tests: passed.
- Frontend: `npm ci`, `npm test` (1432 passed), `npm run build`: passed.
- `make check` as one command was not run; its parts were run separately as listed above (backend with the failures noted).

## Not run

- Docker, Compose, the isolated stack and `scripts/answers-local-trial.sh`: no Docker on the authoring machine. Not even syntax-checked with `bash -n` (the command was not permitted here). The Compose file was read and policy-checked, not rendered by `docker compose config`.
- Any real model, the pinned Qwen4, the relay inside Docker, Docker DNS for the `answer-model-relay` alias, and therefore any latency, residency, quality or `think:false` result. The numbers in spec.md come from the receipts, not from this slice.
- The browser specification `answers-local-qwen.spec.ts`: not run and not type-checked (it is outside `tsc -b`). It is **not** switched on in `scripts/test-containers.sh`, deliberately (hosted CI has no host model). It is skipped without its variable.
- Real PostgreSQL: none run; no database code changed. A5 should re-run the existing PostgreSQL answer suites at the final head.
- Hosted CI: no result.

## Remains

1. A5 runs `scripts/answers-local-trial.sh` on the Mini and the browser specification, and reports the recording honestly (cold calls, `think:false`, the four cases, abstention, no-match, denials).
2. Owner answers to the spec.md open questions before any enablement outside a disposable stack.
3. Independent review (A4) of the relay and the policy edit.

## Risks

- The `answer-model-relay` alias resolution inside the relay container, the 128 MiB limit and the read-only root are copied from the invoice relay and unproven for this one until A5 runs it.
- An abandoned request holds the relay's slot until its deadline (up to 30 s), so the next question can be `unavailable`.
- Both relays can reach the same host runtime and the same loaded model; each serialises only its own calls.
- `think:false` may change answer quality; unmeasured. The earlier probe's citation check scored zero in both modes and so is no evidence either way.
- A cold Qwen4 call is about 5 s (invoice measurement) plus model load; with a 30 s ceiling a first question after idle may feel slow but should fit; this is unverified for answers.
- The A5 validation plan's own cases (204, 403 for unauthenticated, port 9000) do not match the code; this slice follows the spec 115 status contract.

## Harness fix after the first real-stack attempt (A1 receipt `a1-unblocked-trial.PudMKr`)

- Cause: `Session.call` in `scripts/mvp01-owner-seed.py` had a fixed 20 s read timeout, shorter than the 30 s answer deadline, so the first answer request aborted client-side and left no recorded slot.
- Changed: `Session.call` takes a `timeout` (default still 20 s for every other request) and keeps a short bounded error text from an HTTP error body in `last_error`. `scripts/answers-local-trial.py` gives answer requests the configured app deadline (capped at 30 s) plus 15 s, records a transport failure as a failed slot (`http` 0, `ok` false, `error` "client <ExceptionName>") and continues; an HTTP failure line carries the first 300 characters of the error body.
- Not changed: the product deadline, the transport and authorization fences, and the browser specification (its per-test limit is 300 s and its answer wait 60 s, both above the deadline, so no browser timeout caused this).
- Tested: `python3 -m unittest scripts.test_answers_local_trial` (6 tests, includes a timeout slot and the timeout value) and `scripts/test_mvp01_owner.py` (30 run, 5 skipped) pass. This proves driver logic against a fake API only. Not run: the real stack, any model answer, Docker, browser, PostgreSQL, `make check`.
