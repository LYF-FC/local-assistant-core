# Tasks: spec 116

`[x]` means done and checked by the author as stated; `[ ]` means not done. Order follows spec.md, then plan.md.

- [x] T1 Read the constitution rules in `AGENTS.md`, `SPEC_KIT.md`, spec 115, the A2 proposal and trial plan, the A4 review of run 887, the A5 `S4-validation-plan.md` and the invoice relay, its tests and its policy.
- [x] T2 Write spec.md (with clarifications and open questions), plan.md and this file before the code.
- [x] T3 Transport: `ANSWER_RELAY_URL`, `RELAYS`, `task_trial`, `answer_trial`, `answer_option`; trial accepted for the answers task with its own bounds; invoice behaviour unchanged.
- [x] T4 Settings: `document_answer_url`, `_think`, `_keep_alive_seconds`, `_deadline_seconds`.
- [x] T5 Adapter: fifth configuration element, `trial` to the child only when set, kill deadline follows it.
- [x] T6 `answer_model_relay.py` and `infra/core/answers-local.override.yml`.
- [x] T7 Repository policy for the second profile file.
- [x] T8 Tests: relay (`test_answer_model_relay.py`), options (`test_answer_trial_options.py`), the two invoice tests whose assertion changed meaning, Compose policy tests.
- [x] T9 Harness files (shell, driver, browser spec) and the driver logic test, wired into `make policy`.
- [x] T10 Documentation: `docs/DOCUMENT_ANSWERS.md`, `infra/core/README.md`.
- [x] T11 Run ruff, the whole backend suite, the policy targets and the frontend checks; record the result honestly in convergence.md. Done; the backend suite still shows the 51 failures and 652 errors in recovery-set and calendar-fetch tests that spec 115 recorded (not touched here), and `make check` was not run as one command.
- [ ] T12 Run `scripts/answers-local-trial.sh` on the Mini with Docker and the host Qwen4 (A5). Not done by the author: no Docker or model on the authoring machine.
- [ ] T13 Run the browser specification against that stack (A5). Not done by the author.
- [ ] T14 Real PostgreSQL evidence (A5). No database code changed; the existing PostgreSQL answer suites are expected to be re-run by A5 at the final head as usual.
- [ ] T15 Owner decisions on the open questions in spec.md before anything is enabled outside a disposable stack.

- [x] T16 Read the A1 and A5 receipts, the failed run's `report.json` and `error-context.md`, the relay, transport, driver, browser spec and route request model; `trace.zip` and `video.webm` not opened.
- [x] T17 Write the follow-up sections of spec.md and plan.md (after the diagnosis and the code, not before).
- [x] T18 Relay: abandoned caller logged, failure kind and elapsed time logged; tests in `test_answer_model_relay.py`.
- [x] T19 Driver: `sources_sha256`, `probe`, exclusive-lane refusal; tests in `test_answers_local_trial.py`.
- [x] T20 Browser spec annotations and shell steps (`probe`, `browser`, residency record).
- [ ] T21 A5 runs the controlled follow-up in spec.md (two cold runs, exclusive lane). Not done by the author.
- [ ] T22 Owner decision on open questions 6 and 7.
