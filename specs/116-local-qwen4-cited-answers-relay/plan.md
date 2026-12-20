# Plan: spec 116

Written before the code, from the slice brief for task `t_e5e8c46b`, spec 115, the A2 family Docker proposal (option B) and the A4 review of run 887. Option A of the A2 proposal (give the API a host-gateway route) is not taken: it would give the API egress, which the brief and spec 115 rule out.

## Design

1. `local_answer_transport.py`
   - `ANSWER_RELAY_URL` and `RELAYS = {task: relay address}`; `main()` lets a task address only its own relay.
   - `task_trial(task, think, keep_alive, deadline)` with maxima per task (`TRIAL_BOUNDS`); `invoice_trial` and the new `answer_trial` are thin wrappers, so the invoice behaviour and its bounds (1800, 45) are unchanged and answers get (1800, 30).
   - `answer_option` is the same strict parser with an answers error message.
   - `chat_payload`/`select_passages`/`main()` take a trial for either task; a task with no entry in `TRIAL_BOUNDS` has none. The one `/api/chat` call may use the remaining deadline for the invoice task or for an answers call that carries a trial; every other call keeps `min(4, remaining)`.
2. `config.py`: `document_answer_url` (blank, the exact relay address, or a local runtime address), `document_answer_think`, `document_answer_keep_alive_seconds`, `document_answer_deadline_seconds`, validated with the same strict parser; the existing `ollama_url` and `invoice_draft_url` validators stay as they are and still reject the new relay address.
3. `answer_adapter.py`: `configuration()` returns the endpoint (`document_answer_url` or `ollama_url`) and the validated trial as a fifth element (`None` when none of the three options is set); the child body carries `trial` only when it is not `None`; the parent kill deadline follows it.
4. `answer_model_relay.py`: a sibling of the invoice relay (no import from it, no shared state). `permitted_chat` parses the body, validates the content shape and bounds, rebuilds `chat_payload(model, "answers", ...)` with the relay's own trial and requires equality. Start refuses unless enabled, a `qwen4:` tag, a 64-hex digest and valid options.
5. `infra/core/answers-local.override.yml`: the API joins `answer_model` (internal) and gets the relay address and the pin; the relay, in profile `answers-local`, joins `answer_model` (alias `answer-model-relay`) and `answer_model_host`, with the same hardening as the invoice relay.
6. `scripts/check_repository.py` pins that file value for value (`ANSWERS_PROFILE`), generalises the "only the drafting profile may define a relay or declare a model network" rule to "only a reviewed profile file", and keeps every other file out of both profiles' networks and relays.
7. Harness (written, not run): `scripts/answers-local-trial.sh` (isolated Compose recipe copied from the spec 113 host trial, adapted), `scripts/answers-local-trial.py` (stdlib API driver, JSON lines), `frontend/e2e/answers-local-qwen.spec.ts` (screen pass, skipped without its variable, not in `scripts/test-containers.sh`), and `scripts/test_answers_local_trial.py` (driver logic against a fake API, added to the `policy` target).
8. Documentation: `docs/DOCUMENT_ANSWERS.md` (a short section), `infra/core/README.md` (one paragraph) and this spec folder. Status records (`PROJECT_MASTER.md`, `docs/FEATURE_*`, ROADMAP and the like) are updated in the A6 step.

## Decisions and why

- A separate relay, not a widened invoice relay, not API egress: spec 115's own refusal, the A2 recommendation and the brief.
- Options default unset and not sent: spec 115's request and the child's input stay byte-identical (tested), so a deployment that does not opt in cannot change behaviour.
- A 30 second ceiling: the preparation lives 60 seconds, and the response still needs validation, a re-resolve of the session and the release audit.
- Keep-alive allowed but unset in the recorded pass: host memory residency is the owner's call.
- Relay request limit 32,768: the nested JSON can exceed the transport's 16,384 input bytes (spec clarification 2).

## Risks taken on knowingly

- The relay and the one-slot semaphores guard only their own process; the host Ollama can still be asked by both relays at once and serialise them. Not tested.
- An abandoned request keeps the relay slot until its deadline, so the next question inside that window can be `unavailable`.
- A browser cancel cannot stop a running generation on the host; it stops being waited for.

## Check against the spec

Each item of spec.md "What changes" maps to a numbered design item above; tests and tasks are in tasks.md. The spec's open questions are the owner's; none is answered by this plan.


## Follow-up t_c8862d89 (recorded browser timeout)

- Cause analysis first, from receipts only (see spec.md): no request or configuration difference is supported; the host did not answer in 30 s; cold residency and contention both fit and the recording cannot separate them.
- Code change kept to what the evidence shows is broken or missing: the relay's unhandled broken-pipe traceback and its cause-free `chat 502` line; the lack of a comparable evidence digest, an exclusive-lane guard and a residency record in the harness.
- Rejected: raising the deadline or the 30 s maximum, any retry, any warm-up call made by Butler, a second endpoint or model, logging caller content or a hash of it in the relay (its rule is that nothing a caller sent is logged), and making the relay's deadline shorter than the API's (a behaviour change the evidence does not require).
- Check against the spec: each change above traces to a numbered item in spec.md "What changes"; the controlled comparison is a procedure for A5, not something this slice ran.


## Follow-up t_cc25169d (opt-in 45 s ceiling)

- Review first (spec.md table): every layer already follows the one validated trial; the only things that did not were the ceiling constant itself and the driver's client-timeout cap. The preparation life and the source locks are the two costs of a longer wait.
- Smallest change: `MAX_ANSWER_DEADLINE` 45, `PREPARATION_SECONDS` named, driver cap 45, docs, and tests that fix the new bounds, the 10 s margin and the unchanged defaults.
- Rejected: lengthening the preparation life, a retry or warm-up, a fallback endpoint or model, a keep-alive default, a change to the relay's start of its own deadline, changing the harness default away from 30, and any claim about why the French call exceeded 30 s.
- Check against the spec: items 1 to 4 of "What changes" map to the tests in `test_answer_trial_options.py`, `test_answer_model_relay.py`, `test_invoice_trial_options.py` and `test_answers_local_trial.py` listed in tasks.md. The status records are updated in the A6 step.


## Follow-up t_1cf669dc (diagnose the verified 45 s timeout)

- Diagnosis first, from receipts only (spec.md): generation is capped at 256 tokens and every finished call took 1.3 to 13.6 s, so a 30 or 45 s wall points at the host being busy or starved, not at slow generation; relay transport is not indicated; a shared same-model queue is the best fit and unproven, because the lane check only sees other models and no host timing was recorded.
- Smallest change that can separate the causes: a read-only sidecar observer (resident list each second, a fixed 8-token heartbeat at the relay's options and the stack's keep-alive, with the host's own load, prompt, generation and waiting durations), a relay log line that names the timeout phase, and relay log timestamps. Nothing in the product path changes.
- Rejected: raising the ceiling again, repeating the browser run without timing, changing the lane check to infer another client (the host offers no such list), any alternate model or profile (no evidence supports one), a retry or warm-up, and sending any caller or source content to the observer.
- Check against the spec: items 1 to 4 of "What changes" map to `scripts/test_answers_host_observe.py` (observer, in `make policy`) and `test_answer_model_relay.py` (timeout phase); the timestamp flag is unproven.


## Follow-up t_98880518 (context alignment, reconcile onto main)

- Evidence first (spec.md): the receipt shows 16384/65536 alternation, 9 to 42 s reloads, and that the observer's own heartbeat sent 16384. Not a proven explanation for every stall.
- Smallest change: one answers-only opt-in option limited to the two contexts (16384, 65536), carried in the existing trial value as an optional fourth element so every unset path and existing assertion keeps its shape; relay rebuild, transport, settings, Compose, policy pin, shell harness and observer take the same value.
- Rejected: changing defaults, a free context number, touching the invoice profile, editing host or Hermes settings, unloading another model, a retry or warm-up, and building an isolated lane (proposed in spec.md; needs an owner decision and memory).
- Reconcile: merge rather than rebase, so recorded commit ids stay valid; `origin/main` 21563ab merged cleanly.
- Check against the spec: items 1 to 5 of "What changes" map to tests in `test_answer_trial_options.py`, `test_answer_model_relay.py`, `test_invoice_trial_options.py`, `test_repository_compose_tags.py` and `scripts/test_answers_host_observe.py` (tasks.md). Status records are updated in the A6 step.

## Follow-up: slot release ordering (t_8f00e0c8)

- Evidence: the handler returned from the `except` through `reply` before the `finally` released; the success path released first.
- Smallest change: set a failure note in the `except`, release in the `finally`, then reply. Rejected: a test-only sleep or retry (hides a real caller-visible race); releasing earlier than the end of the upstream call (the `with` in `Relay.call` has already closed the client when the exception reaches the handler, so release never precedes the end of upstream work).
- Check against the spec: both "What changes" items map to tasks T40 and T41.
