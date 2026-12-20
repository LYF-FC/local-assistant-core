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

## Follow-up t_c8862d89: the recorded browser timeout

Branch engineering only; nothing merged, accepted or enabled. Status records are updated in the A6 step.

### Diagnosis (receipts read, nothing re-run against a model)

Read: A1 `a1-trusted-browser.dd4zpS`, A5 `a5-exact-trial.5HQsEq`, the failed run's `report.json` and `error-context.md`. **Not opened:** `trace.zip` and `video.webm` (the session could not unpack files outside the worktree). Established: the browser's first answer was `unavailable` at 30.109 s (the full deadline) with the source excerpt shown; the relay's 502 was an upstream `ReadTimeout`; no `refused 403` appears, so the model request was the exact permitted one; the browser's `max_bytes` equals the API default. Not established: why the host took over 30 s (cold residency and contention both fit; the browser lane recorded neither residency nor timing), and the two lanes' evidence was never compared by digest. Timeout handling itself behaved as designed.

### Implemented

| Item | Where |
|---|---|
| Abandoned caller logged instead of a traceback; failure kind and elapsed time logged (no caller content) | `backend/app/answer_model_relay.py` |
| `sources_sha256` per answer line; `probe` command; exclusive-lane refusal | `scripts/answers-local-trial.py` |
| Digest, `max_bytes` and request annotations | `frontend/e2e/answers-local-qwen.spec.ts` |
| `BUTLER_ANSWERS_TRIAL_STEP` (`ask`, `probe`, `browser`), lane check, `residency.txt` | `scripts/answers-local-trial.sh` |
| Follow-up sections | `spec.md`, `plan.md`, `tasks.md` |

Unchanged: deadline and its 30 s maximum, authorization, endpoint and model pinning, no fallback, the 502 status, the generation slot, the route contract, migrations and grants. The spec, plan and tasks sections were written after the diagnosis and the code, not before.

### Tested, and at which level

- New relay tests (timeout logged with kind and elapsed time and no caller content; abandoned caller raises nothing) and driver tests (probe asks only the first case; refuses a non-exclusive or unreadable lane; digest depends on ranges and text only): pass. Whole `test_answer_model_relay.py`: pass. `scripts/test_answers_local_trial.py`: 9 tests pass. Relay and driver tests use loopback fixtures and a fake API.
- `make check` as one command did not finish: its backend step was killed by the 10 minute background limit just after reporting 51 failed, 3485 passed, 652 errors, the same failure and error counts spec 115 and the earlier 116 convergence recorded (recovery-set, recovery-staging and calendar-fetch tests, untouched here; the base was not re-run). Ruff check and format: clean. `make policy`: passed. Frontend `npm ci`, `npm test` (1432 passed), `npm run build`: passed.

### Not run

- The browser specification change (not run, not type-checked: outside `tsc -b`); it stays off in `scripts/test-containers.sh` on purpose (hosted CI has no host model).
- `scripts/answers-local-trial.sh`: not run and not syntax-checked (`bash -n` was not permitted here); the new `probe` and `browser` steps and the lane check are unproven against Docker and the host runtime.
- Any real model, Docker, the isolated stack, PostgreSQL (no database code changed), hosted CI.

### Remains

1. A5 runs the two cold, exclusive-lane comparisons in spec.md (API `probe`, then browser) and reports the numbers honestly.
2. Owner answers to open questions 6 and 7 (and the earlier ones) before any enablement.
3. The relay's deadline still starts a little after the API's, so on a timeout the relay always replies to an abandoned caller; now logged, not changed.

## Follow-up t_cc25169d: an opt-in 45 second answer ceiling

Branch engineering only; nothing merged, accepted, enabled or run against a model. Base `1fd033d1`. Status records are updated in the A6 step. The 45 second figure is a candidate for the owner's quality preference, not an accepted setting.

### Implemented

| Item | Where |
|---|---|
| `MAX_ANSWER_DEADLINE` 30 to 45 (valid range of `BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS` is now 12 to 45; unset stays 12 s and 4 s per call) | `backend/app/local_answer_transport.py` |
| `PREPARATION_SECONDS = 60` named (value unchanged) | `backend/app/document_answers.py` |
| Driver client timeout cap follows (45 s plus 15 s) | `scripts/answers-local-trial.py` |
| Docs | `docs/DOCUMENT_ANSWERS.md` |
| Follow-up sections | `spec.md`, `plan.md`, `tasks.md` |

Unchanged: model pin and `qwen4:` prefix, digest check, fixed scope, exact-rebuild gate, relay topology and network (no cloud path), no retry, fallback, warm-up or keep-alive default, authorization, the invoice relay and its bounds, the 60 s preparation life, the harness default deadline (30), migrations and grants. The spec section was written after the review and before the code; its clarifications and test list were finished after it.

### Tested, and at which level

- `ruff check` and `ruff format --check`: clean.
- With `--allow-unix-socket` (the sandbox blocks the socket pair the route test client needs): `test_answer_trial_options.py`, `test_document_answers.py`, `test_document_answers_retrieval.py`, `test_answer_adapter.py`: 96 passed. Without it, 5 route tests of `test_answer_trial_options.py` error at fixture setup, as every route test does on this machine. `test_answer_model_relay.py` and `test_invoice_trial_options.py` pass (222 passed across the three files).
- New or changed assertions: 45 accepted and 46 refused at settings, transport, child and relay start; the one generation may wait past 30 s up to 45 s while manifest reads keep 4 s; the ceiling is at least 10 s under the 60 s preparation life; defaults unset; invoice bounds still `(1800, 45)`; driver timeout 60 s at 45 and never above. Two invoice-test assertions whose meaning changed (the invoice maximum used to be refused for answers) were rewritten, stated in the test.
- `python3 -B -m unittest scripts.test_answers_local_trial`: 9 passed. `make policy`: passed.
- `make check`: the backend step ran to its end: 3487 passed, 51 failed, 652 errors, the same failure and error counts recorded in the earlier 116 convergence (recovery-set, recovery-staging and calendar-fetch tests, and route tests that need a socket pair; untouched here; the base was not re-run), so the run stopped at the backend step and the steps after it in `make check` did not run. Frontend untouched and not re-run.

### Not run

Docker, the isolated stack, `scripts/answers-local-trial.sh`, any real model, the browser specification, real PostgreSQL (no database code changed), hosted CI. The receipt `controlled-cold.nZVHVW` was not opened (outside the worktree); its numbers are quoted from the brief. No latency, quality or cause result exists for 45 s.

### Remains

1. A5 runs the one-pass validation in spec.md with the pinned model (candidate: `BUTLER_DOCUMENT_ANSWER_THINK=false`, `BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS=45`).
2. Owner answers to open questions 4 and 8 (and the earlier ones) before any enablement on the family stack.
3. Risks: source rows stay share-locked up to 45 s during a model wait; the margin under the 60 s preparation life is 15 s; an abandoned request holds the relay slot until 45 s, so the next question can be `unavailable`.

## Follow-up t_1cf669dc: diagnose the verified 45 second timeout

Branch engineering only; nothing merged, accepted, enabled or run against a model. Base `11e424f1`. Status records are updated in the A6 step.

### Diagnosis (receipts read; no model, host runtime or Docker used)

Read: `controlled-cold.nZVHVW`, `recorded-45s.iGPqPo`, `a5-exact-trial.5HQsEq`, `a1-unblocked-trial.PudMKr`, the A4 packets, the relay and transport code, and the host runtime log directory. Established: the request is capped (256 tokens, fixed options) and every finished call took 1.3 to 13.6 s, so generation speed alone does not fit a 30 or 45 s wall; relay transport is not indicated (`tags 200` immediately before, exact request, 502 at its own deadline); all three failures were browser runs and none of the API runs failed; the lane check cannot see another client of the same model. **Not established:** which of a shared same-model queue, a reload, host starvation or the browser lane caused the stall. No host timing exists for any run, and the host runtime log holds no request line for 19 or 20 December, so the runtime that served them logged elsewhere. No alternate model or profile is supported by this evidence; no model or product-limit decision is returned.

### Implemented

| Item | Where |
|---|---|
| Read-only one-pass observer: resident list per second, fixed 8-token heartbeat with the host's own load, prompt, generation and waiting durations, a plain reading | `scripts/answers-host-observe.py` |
| Relay timeout line names its phase (`timeout ReadTimeout`/`ConnectTimeout`) | `backend/app/answer_model_relay.py` |
| Relay log captured with `--timestamps` | `scripts/answers-local-trial.sh` |
| Observer test added to `make policy` | `Makefile` |
| Follow-up sections | `spec.md`, `plan.md`, `tasks.md` |

Unchanged: deadline and its 45 s maximum, defaults, authorization, pin, exact-rebuild gate, 502 status, slot, migrations and grants. The spec and plan sections were written after reading the receipts and before the code.

### Tested, and at which level

- `scripts/test_answers_host_observe.py` (new, 7 tests, fake loopback host): request is fixed and synthetic with the stack's keep-alive; quiet, queued, load/slow-generation, host-error and wrong-context readings; output files; refusal of a worktree or relative path. Logic only.
- `test_answer_model_relay.py`: 83 passed (with `--allow-unix-socket`), including the updated timeout-phase assertion.
- `make policy`: passed (includes the new test and `test_answers_local_trial.py`, 9 tests).
- `make check`: ruff check and format passed; the backend step ran to its end with 3487 passed, 51 failed, 652 errors, the same counts as the earlier 116 convergence (recovery-set, recovery-staging, calendar-fetch and socket-pair route tests, untouched here; the base was not re-run), so `make check` stopped there and the frontend step did not run in it. Frontend untouched and not re-run.

### Not run

The observer against a real host (its reading of the host's duration fields, and that a resident list exposes `context_length`, are from knowledge of the runtime and unconfirmed), `scripts/answers-local-trial.sh` (not run, not syntax-checked; one flag changed), Docker, the stack, any model, the browser specification (stays off in `scripts/test-containers.sh`: hosted CI has no host model), PostgreSQL (no database code changed), hosted CI.

### Remains

1. A5 runs the one-pass observation in spec.md with A4 agreed off the pinned model for the window, and reports the recording honestly.
2. Owner answers to open questions 9 and 10 (and 3, 4, 6, 8 if the host proves slow) before any enablement.
3. Risks: heartbeats add a small request to the run; with keep-alive 0 the observer can only watch the resident list; the thresholds are judgements.

## Follow-up t_98880518: opt-in answer context aligned to the resident one; reconciled onto main

Branch engineering only; nothing merged, accepted, enabled or run against a model. Base was `1097313f`; `origin/main` `21563ab` (PR #159) is merged in by merge commit (clean, no conflict, no Spec 116 file touched), so earlier commit ids stay valid. Status records are updated in the A6 step. This repairs Muse's routing; no model selection and no owner acceptance. The spec, plan and tasks sections were written before the code.

### Implemented

| Item | Where |
|---|---|
| `BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS`: unset (default, 16384) or exactly 16384 or 65536; fourth trial element only when set; the invoice task refuses it | `backend/app/local_answer_transport.py` |
| Settings field and strict parser, adapter option set, relay start option | `backend/app/config.py`, `answer_adapter.py`, `answer_model_relay.py` |
| Compose pass-through to API and relay, policy pin | `infra/core/answers-local.override.yml`, `scripts/check_repository.py` |
| Trial shell validates, passes and records the context in `run.txt` | `scripts/answers-local-trial.sh` |
| Observer `--context` (heartbeat and churn reading, recorded in `summary.json`) | `scripts/answers-host-observe.py` |
| Docs | `docs/DOCUMENT_ANSWERS.md`; spec.md follow-up (memory and operating limits, open questions 11 and 12) |

Unchanged: defaults (16384, nothing set), input and output caps, model and endpoint pin, 45 s maximum, `think` rule, invoice profile, single generation slot, fail closed, relay container limits, migrations and grants (none; nothing awaits owner approval on a database account). Global host and Hermes contexts untouched; no isolated lane built (proposed only).

### Tested, and at which level

- Ruff check and format: clean. New tests cover settings, parser, trial shape, payload, invoice refusal, adapter and child, transport and relay start, forward and refuse (`test_answer_trial_options.py`, `test_answer_model_relay.py`) and the observer (`scripts/test_answers_host_observe.py`, 9 tests). Loopback fixtures and a fake API only.
- With `--allow-unix-socket`: the answer trial options, relay, invoice trial options, compose tags, adapter and document answers suites passed except one test I then fixed (`invoice_trial` rejects a fourth argument with `TypeError`); `test_answer_trial_options.py` then 66 passed.
- `make check`: the backend step ran to its end: 3589 passed, 51 failed, 652 errors (526 s). The failures and errors are the recovery-set, recovery-staging and one calendar-fetch test (macOS) recorded in earlier entries; the only non-recovery failure is that calendar test; the base was not re-run. As before `make check` stopped at the backend step. `make policy` passed separately. Frontend untouched and not re-run.

### Not run

`bash -n` and the trial shell (not permitted here), Docker, Compose rendering, the stack, any real model, the browser specification (stays off in `scripts/test-containers.sh`: hosted CI has no host model), PostgreSQL (no database code changed), hosted CI. That 65536 removes the reload, and the memory figure (about 66.6 MB more resident than at 16384, from the receipt), are not confirmed by any run of this slice.

### Remains

1. A5 runs the one-pass synthetic browser validation in spec.md with the observer (`--context 65536`) and reports honestly, including a stall that is not a reload.
2. Owner answers to open questions 11 and 12 (and the earlier ones) before any enablement.
3. Fresh hosted CI at the final head (A4/A5).

## Follow-up: slot release ordering (t_8f00e0c8)

### Implemented

- `backend/app/answer_model_relay.py`: the slot is released once, after the upstream call ended and before any chat reply, including the 502 (before, the 502 was sent first). Limits, auth, pinning, deadline and status codes unchanged.
- `backend/tests/test_answer_model_relay.py`: three new tests (see spec.md).

### Tested

- `pytest tests/test_answer_model_relay.py tests/test_answer_trial_options.py --allow-unix-socket`: 160 passed (macOS, in-process loopback fixtures).
- The new ordering test failed with the old ordering temporarily restored and passes with the fix. The original test passes locally under either ordering (timing), so it is not the proof; the new test is.

### Not run

Linux (none here; hosted CI is the Linux evidence), PostgreSQL, browser, Docker, live host and model. No browser test added.

### Remains

1. Fresh hosted CI at the final head (A4/A5).
2. Earlier open owner questions are unchanged.
