# Spec 116: opt-in local Qwen4 cited answers in the family Docker stack

Family alpha, S4 follow-up to [spec 115](../115-bounded-document-passage-retrieval/spec.md) (Gate 2, CORE-10 / DOC-02). Synthetic data only. This document claims no gate acceptance, no model-quality result and no status change. Nothing here is activated: every new switch defaults off.

## Source of this contract

The slice brief is task `t_e5e8c46b`, released by A1 under standing delegation at base `74df659` (the Spec 114 merge, PR #158, on top of the Spec 115 merge, PR #157). It is not an owner decision. It read, and this spec follows, in this order: the constitution and `AGENTS.md`, spec 115 (its "Local-model configuration" section and open questions), the A2 family Docker connection proposal (`A2-FAMILY-DOCKER-CONNECTION.md`, its option B), the A2 trial plan, the A4 review of run 887 and the A5 `S4-validation-plan.md`.

The A5 plan is a dry-run document with placeholder fixtures. Parts of it do not match this code (an empty result as HTTP 204, an unauthenticated query as 403, `synthetic_answer_model` as the Qwen4 service on port 9000, a "relay-answer" container that must not exist). The A1 reconciliation of spec 115 already corrected the fixture point, and this spec follows the code and the spec 115 status contract (`no_sources` with HTTP 200, 401/403 for an unauthenticated or unauthorised caller). The plan's case list is kept as categories: accent-folded FR/ES/EN ranking, no-match, account denial, stale or revoked source, exact quotations, selector abstention or failure, and a synthetic local-model run.

## The problem

At `74df659` the answer transport can reach a host model only from a host-direct API (A2 trial plan, D1). In the production-like Compose stack the `api` service sits on two internal networks and has no route to the host (spec 115, "Can the existing answer transport reach local inference in Compose? No."). Run 887 on the Mini also showed that, with the transport as it stands, every answers call is cold (`keep_alive` 0) and each non-manifest call is cut at 4 seconds; all five language cases ended `unavailable` at 4.28 to 4.48 seconds (A4 review). So the Docker path needs a connection and an honest answer to the latency question before a family trial can show a cited answer.

## What changes (code, default off)

1. **`answer_model_relay`** (`backend/app/answer_model_relay.py`, `infra/core/answers-local.override.yml`, profile `answers-local`): a sibling of the spec 082 invoice relay that shares nothing with it. Own listening name `answer-model-relay`, own internal network `answer_model`, own host-facing network `answer_model_host`, own switch, pin, options and one-slot generation semaphore, own server banner and log prefix. It publishes no port, has a read-only root, drops all capabilities, sets `no-new-privileges`, 32 pids and 128 MiB, and takes no upstream address from a caller (fixed `http://host.docker.internal:11434`).
   - Allowed: `GET /api/tags` (answered with only the pinned model's entry; the pinned manifest is verified first) and `POST /api/chat` whose body, after parsing, equals exactly the request `local_answer_transport.chat_payload()` builds for the `answers` task from the question, language and sources it contains. Everything else is refused before the host.
   - Bounds: request at most 32,768 bytes, response at most 32,768 bytes, question 2 to 500 characters, language `en`, `fr` or `es`, one to eight sources with exactly the four keys, the sources at most 8,192 bytes together, one generation at a time (a second is refused with 503, not queued), and the options' deadline as wall clock.
   - Pin: it will not start unless `BUTLER_DOCUMENT_ANSWERS_ENABLED` is exactly `true`, the model tag matches `qwen4:` plus a plain tag suffix, and the digest is 64 lowercase hex. The tag is the owner's Qwen4 family only; any other family is refused at start. The pin itself is not baked in: the operator supplies it, and the manifest check before and after the call refuses a different digest.
2. **Transport** (`local_answer_transport.py`): a second relay constant `ANSWER_RELAY_URL`; each task may address only its own relay (`RELAYS`); the invoice relay is unchanged and still invoice-only. The options validator became `task_trial(task, ...)` with the maxima per task; `invoice_trial` keeps its exact behaviour and `answer_trial` is new.
3. **Answers-only options** (default unset; each is parsed by the same strict parser as the invoice options, but they are separate settings with their own names and their own bounds, not a copy of the invoice settings and not a general model profile):
   - `BUTLER_DOCUMENT_ANSWER_THINK`: only `false` (answer only, reasoning off). Unset sends nothing.
   - `BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS`: 12 to 30 (the invoice maximum is 45; a prepared answer lives 60 seconds, which must also cover validation and the release audit).
   - `BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS`: 0 to 1800. This is host-memory residency of a roughly 22 GB model; it is off by default and is the owner's decision (open question 3).
   - `BUTLER_DOCUMENT_ANSWER_URL`: the relay address (`http://answer-model-relay:11434`, accepted nowhere else) or a local runtime address; blank means the existing `BUTLER_OLLAMA_URL`. The existing `BUTLER_OLLAMA_URL` and the invoice URL setting both still reject the relay address.
   - When any option is set the adapter validates the trio, passes it to the child as `trial`, and the one `/api/chat` call may use the remaining deadline; manifest calls keep `min(4, remaining)`. When none is set the child receives byte-identical input as before, every call keeps 4 seconds, and `chat_payload` is unchanged. The tuple is part of the prepared configuration, so changing an option between preparation and dispatch returns the existing `409 answers.preparation_changed`.
4. **Repository policy** (`scripts/check_repository.py`, `test_repository_compose_tags.py`): the committed `answers-local.override.yml` is pinned value for value like the drafting profile; only a reviewed profile file may define a relay or declare a model network; no other file may join either profile's networks or relay. The policy edit is part of what needs review (open question 1).
5. **Recorded harness for A5** (`scripts/answers-local-trial.sh`, `scripts/answers-local-trial.py`, `frontend/e2e/answers-local-qwen.spec.ts`): see "Harness".

Unchanged: the answer route, request and response contract, statuses, scopes, `documents.visible`, active and reviewed fences, byte budgets, ranking, `validate_selection`, quotation rebuilding, selector schema (at most five passages), audit contents, the invoice relay, invoice drafting and every migration and grant.

## Latency, `think` and residency: what is and is not known

Read from the durable receipts; **nothing was measured by this slice's author** (no Docker and no loaded model on the machine where this was written).

| Evidence | What it shows |
|---|---|
| Spec 113 host trial (invoice route, head `bcabe575`) | pinned `qwen4:35b-a3b-q4_K_M`, cold 5.034 s, warm 3.003 s, 21,985,901,935 bytes in VRAM |
| Run 887 (A4 review) | five language cases `unavailable` at 4.28 to 4.48 s: the 4 s per-call cap on a non-streamed generation; the wrong-digest case was refused in 0.267 s and the no-match case made no model call |
| Think probe (Mini, 4 requests per mode, cap 4 s) | `think:false`: 4 of 4 completed, 3.124 to 3.507 s, 24 to 26 generated tokens; `think` unset: 1 of 4 completed, 3 timeouts at the cap |

Findings. (a) With `think` unset the generation overruns the 4 second cap about three times in four; `think:false` fits under 4 s warm in that probe, but only by 0.5 to 0.9 s, and a cold start (about 5 s measured for invoices) does not fit. (b) The probe's own citation check scored 0 expected hits in both modes, so it is **no evidence of answer quality**, for or against `think:false`. (c) Whether answer-only (`think:false`) lowers quality on the four cases is therefore unmeasured; the harness records it.

Decision made in this slice: provide the three bounded, answers-only, default-off options, so that the trial can run `think:false` with a 30 second deadline and a cold (keep-alive 0) model, which holds quality and local residency fixed (no external or paid model, nothing left resident in host memory by Butler). Warm residency is available (`KEEP_ALIVE_SECONDS`) but is left unset; whether Butler may keep a 22 GB model resident on the family Mini is the owner's decision. The brief's phrase "quality and local residency" is read as: prefer answer quality and keep inference on the local host. If it meant residency of the model in memory, that is open question 3.

A longer deadline makes an interactive question wait up to 30 seconds. The route has no client timeout (the user can abandon; the screen cancels and discards a late answer), so a waiting request is bounded by the deadline and by the 60 second preparation life. Cancelling in the browser aborts only the browser's request: the API process finishes or kills its own bounded child at the deadline, and the relay's generation slot is held until its own deadline, so a following question inside that window can get `unavailable` (503 from the relay). This is stated, not hidden, in the risks.

## Honesty, budget and isolation (all tested at the SQLite or unit level)

- Disabled, unconfigured, wrong digest, manifest drift, deadline, slow or truncated reply, relay refusal, relay 502/503 and a missing relay each give `unavailable` or `invalid_answer` with no partial answer and no sources released as an answer.
- No-match gives `no_sources` with no model call; budget overflow keeps `413 answers.context_limit`; abstention (`insufficient`, `conflicting`) and malformed or out-of-range citations keep their spec 115 outcomes.
- Authorisation, scope, review, revision and source-identity fences run before dispatch exactly as in spec 115; the relay cannot widen them because it only forwards what the API already rebuilt and it rebuilds and compares the request itself.
- Another account: authenticated but wrong scope is 401/403 from the existing authority check (spec 115 and `test_documents_isolation.py`); the harness exercises it live.

## Harness for A5 (written; not run)

`bash scripts/answers-local-trial.sh <head-sha> <absolute-output-dir>` mirrors the spec 113 host trial recipe: clean worktree at the stated head, host holds exactly the pinned tag and digest, the repository's isolated-stack preflight on the base configuration, a check that the answers profile adds only the relay and its two networks, an isolated Compose project (own project name, database `butler_test_ans116`, ports 29950/29954, subnets in `172.29.247.0/24`), synthetic accounts `mvp01-owner` and `mvp01-peer`, then `scripts/answers-local-trial.py`:

1. `seed`: upload and review the corpus (English, French, Spanish, a late-passage French document, a decoy) in `household_shared` and one private document in `member_a_private`.
2. `ask`: the four cases (`en`, `fr`, `es-unaccented`, `fr-late`: the same questions and corpus as the earlier think probe, kept verbatim), then `unanswerable` (lexically matching, answer absent: expect an abstention), `no-match` (expect `no_sources` and no model call), and the denials (the second account in the owner's private scope, in the shared scope it does not hold, and in its own scope). Each is one JSON line: status, `model_invoked`, wall seconds, sources, whether the decoy was cited, host model residency before and after, `ok` and problems. An `answered` check requires every quotation to equal the stored lines of its range, to come from the expected document, to contain the expected text and to carry `execution_allowed: false`.
3. `clean`: forget what was created. The stack is removed with its volumes.

The browser specification `frontend/e2e/answers-local-qwen.spec.ts` repeats the cases through the real screen after `seed` and checks the quotation region and the second account's view. **It is not switched on in `scripts/test-containers.sh`**, deliberately: hosted CI has no host Qwen4, so a copy there could only fail or, skipped, look green. It is skipped without `BUTLER_ANSWERS_LOCAL_QWEN_BROWSER_TESTS=1`, and it, the shell script and the live driver were not executed by the author. The driver's logic (grounding checks, denials, leak detection, summary) is covered by `scripts/test_answers_local_trial.py` against a fake API, which proves the judgement, not the stack.

## Database and grants

None. No migration, table, column, index, grant, role or audit event type is added or changed (the options are environment settings; the existing `answers.*` audit events and metadata are unchanged). Nothing awaits owner approval on a database account. What does await owner approval is the **connection topology** (a new internal and a new host-facing Docker network and a relay container, plus the policy edit that lets a second profile file define a relay), the **model pin** and the **residency** setting; see the open questions.

## Test plan and levels

| Level | What | Run by the author |
|---|---|---|
| Unit and in-process socket (`test_answer_model_relay.py`) | every allowed call; every other route, method, query and body refused before the host; wrong, remote and duplicate manifests; second generation refused; deadline frees the slot; start refusal without the exact Qwen4 pin or with bad options; no state shared with the invoice relay; each relay addressable only by its own task | yes |
| Unit (`test_answer_trial_options.py`, `test_invoice_trial_options.py`) | unset equals spec 115; strict parsing and bounds in settings, transport, relay; per-call limits (4 s without options, deadline for the one generation with); kill and slot release; route cases `answered`, `unavailable`, `insufficient`, `invalid_answer`; changed options give 409; invoice maxima do not carry over | yes |
| Policy (`test_repository_compose_tags.py`, `check_repository.py`) | the profile is pinned value for value; other files cannot reach either relay or network | yes |
| Existing answer and retrieval suites | unchanged and passing | yes |
| Harness logic (`scripts/test_answers_local_trial.py`) | judgement of a recording against a fake API | yes |
| Real stack, real Qwen4, Docker, browser, real PostgreSQL | the harness above | **no** (no Docker or model here; A5 runs it) |

## Clarifications

1. *Why not the options as invoice settings?* The brief forbids copying invoice-only settings into a general profile. Answers have their own names, their own maxima (30 s, not 45) and their own switch; the strict parser is shared code, not shared settings.
2. *Why a request limit of 32,768 and not the 16,384 spec 115 proposed?* The transport accepts 16,384 bytes of input, but the relay sees that content nested inside another JSON string, which can be larger for text with quotes or newlines. Refusing a legitimate request would look like a model outage. The content is still bounded to 8,192 bytes of sources and 500 characters of question.
3. *Why must the tag start with `qwen4:`?* The brief permits only the owner's Qwen4 pin. The digest check remains the identity check; the prefix stops the relay from ever being started for another family.
4. *Why does the dispatch response not carry `retrieval`?* Unchanged from spec 115: `retrieval` is in the preparation response only, and the one-call route returns the dispatch response. Not changed here (A4 noted the ambiguity; it is a spec 115 matter).
5. *Why no keep-alive in the recorded pass?* Residency of the model in host memory is a separate owner decision. The pass runs cold so its numbers are the worst honest case, and A5 may add a second pass with a warm profile.

## Open questions (the owner has not answered any)

1. Is a dedicated `answer_model_relay` (a second host-facing container beside the invoice relay) the accepted connection for the family Docker stack, including the repository-policy allowance for a second profile file?
2. Which Qwen4 tag and digest are the answer pin, and may answers and invoice drafting use the same host runtime and the same loaded model (they can contend for it; each relay serialises only its own calls)?
3. May Butler keep the model resident (`KEEP_ALIVE_SECONDS`), and for how long? Does "local residency" in the brief mean data locality only, or memory residency too?
4. Is a 30 second ceiling on an interactive answer acceptable, or should an answer slower than 12 seconds simply report `unavailable`?
5. Is `think:false` (answer only) acceptable for quality, once the harness has recorded the four cases? It is unmeasured here.
6. The spec 115 questions about the candidate cap, the five-passage selector limit and the plural fold remain open.


## Follow-up t_c8862d89: the recorded browser timeout (diagnosis, no model run by the author)

The slice brief is task `t_c8862d89`, released by A1 under standing delegation at head `5b57bcda`. It is not an owner decision. This section was written after the diagnosis and the small code change, not before them.

### What the recording shows (read, not re-run)

Sources read: A1 receipt `a1-trusted-browser.dd4zpS` (`run.txt`, `relay.log`, `browser.log`, `run-browser.sh`, `browser-hook.sh`), A5 receipt `a5-exact-trial.5HQsEq`, and the Playwright `report.json` and `error-context.md` of the failed run. The `trace.zip` and `video.webm` were **not opened** (the author's session could not unpack files outside the worktree), so nothing below rests on them.

| Fact | Source |
|---|---|
| Head `5b57bcda`, pinned `qwen4:35b-a3b-q4_K_M`, `think=false`, deadline 30, keep-alive 600; the browser run exited 1 | `run.txt` |
| TLS trusted, login 200; the first browser question (`en`, scope shared, `max_bytes` 8192) returned `unavailable`, `model_invoked=true`, wall **30.109 s** (the whole 30 s deadline); the page still showed the one selected source (lines 1 to 4) and "Local model unavailable · source excerpts remain available" | `report.json`, `error-context.md` |
| Relay log: `tags 200`, then `chat 502`; no `refused 403` line | `relay.log` |
| The 502 is an `httpx.ReadTimeout` while waiting for the host's response headers in `Relay.call`; the `BrokenPipeError` came afterwards, when the relay wrote its 502 to a caller that had already gone | `relay.log` traceback |
| Same head, same options, API driver: `en` 13.64 s (model resident before and after), `fr` 1.3 s, `es` 2.855 s, `fr-late` 5.063 s, abstention 4.61 s; 9 of 9 | `a5-exact-trial` `report.jsonl` |
| The browser lane recorded no host residency and no relay timing | `run-browser.sh`, `browser-hook.sh` |

### What can and cannot be concluded

- **A request or configuration difference is not supported.** The relay rebuilds the only permitted generation request from the question, language and sources it receives and refuses any other body before the host with `refused 403`; there is none in the log, so the model request was exactly the one `chat_payload` builds for these options. The browser's `max_bytes` is 8192, which equals the route default the API driver uses, and the failing case selected one source, as the API case did. This is inference from the relay's gate and the page; the two lanes' evidence was **not** compared by digest, because neither recorded one (now added, below).
- **Timeout handling behaved as designed.** The call was bounded at the 30 s deadline, the answer was an honest `unavailable` with the source excerpts, there was no fallback to another model or endpoint, authorization and pinning were untouched, and the browser got HTTP 200 with that status.
- **The host did not answer within 30 s.** Why is **not known**: cold residency (the host loads a roughly 22 GB model; the first API call took 13.64 s even though the model was reported resident, so a first call is not cheap, and a load from a cold file cache can plausibly be longer) and contention (the browser lane runs a Chromium container with video on the same machine; nothing records what else the host ran) both fit, and nothing recorded separates them. Residency before the browser pass was not recorded.
- **Two defects were concrete and are fixed in code:** (1) the relay raised an unhandled `BrokenPipeError` traceback when a caller had already given up; (2) its log said only `chat 502`, with no cause or elapsed time, which is why this diagnosis could not tell a host timeout from a refusal without reading a traceback. A third effect is not changed: the relay's deadline starts when it receives the generation request, a little after the API's own deadline starts, so the API always gives up first on a timeout and the relay's reply is always to an abandoned caller.

### What changes (default behaviour, bounds and authorization unchanged)

1. `answer_model_relay.py`: replying to a caller that has gone is an `abandoned` log line, not a traceback; a failed generation logs its kind (`timeout` or the exception name) and elapsed seconds, never anything the caller sent. Deadline, slot, exact-rebuild gate, pin and the 502 status are unchanged.
2. `answers-local-trial.py`: every answer line carries `sources_sha256`, the SHA-256 of the line ranges and quoted text the route offered the model; a new `probe` command asks only the first case and refuses to run unless the host's resident models are only the pinned one (an exclusive lane).
3. `answers-local-qwen.spec.ts`: the first-case annotation also carries the same digest and `max_bytes`, and a `request` annotation carries the browser's request body without the question.
4. `answers-local-trial.sh`: `BUTLER_ANSWERS_TRIAL_STEP` = `ask` (default, unchanged), `probe` or `browser` (the external recorded-browser hook); every step checks the lane before running and records `residency.txt`.

No migration, grant or database change; nothing awaits owner approval on a database account. The deadline maximum (30 s), keep-alive default (off) and the decision whether Butler may keep a 22 GB model resident remain open (below).

### Controlled follow-up for A5 (smallest that separates the causes)

Exclusive lane (the script refuses otherwise), same stack and head, cold start each time, one question:

1. Unload the pinned model on the host, then `BUTLER_ANSWERS_TRIAL_STEP=probe bash scripts/answers-local-trial.sh <head> <out-1>` (API, cold).
2. Unload again, then `BUTLER_ANSWERS_TRIAL_STEP=browser BUTLER_ALPHA_BROWSER_HOOK=<hook> BUTLER_ALPHA_BROWSER_MOVIES=<dir> bash scripts/answers-local-trial.sh <head> <out-2>` (browser, cold).
3. Compare `probe.jsonl` (`wall_seconds`, `sources_sha256`, `max_bytes`) with the browser's `case en` and `request` annotations in its `report.json`, the two `residency.txt` files and the two relay logs.

Reading: both cold calls near or past 30 s means the cold load itself does not fit the deadline on this host (an owner decision, not a bug); the API call cold under 30 s and the browser call not, with equal digests, points at something in the browser lane (investigate its timing, not the product request); both pass means the first failure was host contention in that run. The same unload is needed for the browser run because the model stays resident for the keep-alive (600 s) after the first.

### Open questions added (the owner has not answered any)

6. If a cold first question does not fit 30 s on the family Mini, which does the owner prefer: a longer deadline (the 60 s preparation life caps it below 60), a keep-alive so the model stays resident (host memory of about 22 GB), a warm-up the operator triggers, or accepting `unavailable` with source excerpts for the first question after idle? Nothing here chooses.
7. May the trial lane ever unload the host model itself (a host-runtime change), or does that stay a manual operator step? This slice makes A5 do it.


## Follow-up t_cc25169d: an opt-in 45 second answer ceiling (synthetic-only candidate)

The slice brief is task `t_cc25169d`, released by A1 under standing delegation at head `1fd033d1`. It is not an owner decision, and the 45 second figure is a candidate for the owner's quality preference, not an accepted setting. A1 authorised a synthetic-only test of a finite 45 second opt-in ceiling; defaults stay unchanged and enabling the family stack is separate. The review and the first draft of this section came before the code change; the clarifications, validation plan and test list were completed after it.

### What the brief reports (taken from the brief, not re-read)

The receipt `durable/receipts/spec116/controlled-cold.nZVHVW` is outside this worktree and was **not opened** by the author. The brief says: cold API question `en` succeeded in 2.746 s; the browser `en` question succeeded in 7.584 s with the same exact source digest; the browser `fr` question that followed timed out at 30.091 s; the relay tags were healthy and the pinned model was the sole resident model before and after. No cause is claimed here: a cold-start diagnosis is not supported by these numbers (the cold API call was fast), and a 30 s ceiling cannot be shown to be the cause of a call that did not finish in 30 s, only to have cut it.

### Review of the nested deadlines (read from the code)

| Layer | Bound today | Follows the ceiling? |
|---|---|---|
| Settings, transport, relay start | all use `task_trial("answers", ...)`, whose maximum is `MAX_ANSWER_DEADLINE` (30) | yes: one constant |
| API parent process | kills the child at `seconds` after `Popen` (`answer_adapter._select`) | yes, from the validated trial |
| Child transport | one `/api/chat` read may use what is left of `seconds` after the manifest check | yes |
| Relay | deadline is `seconds` after it receives the generation request, so it ends after the API's own | yes, same trial; the API still gives up first |
| Preparation life | 60 s from `prepare`, rechecked after the model call (`409 answers.preparation_expired`) | **margin shrinks from 30 s to 15 s at a 45 s deadline** |
| Source row locks | share-locked through dispatch, which includes the model wait | held up to 45 s instead of 30 s (writers to those rows wait) |
| Browser screen | no client timeout; cancel aborts the browser request only | unchanged |
| Browser test | answer wait 60 s, test limit 300 s | 15 s margin; unchanged |
| Driver client | `answer_timeout()` capped the app deadline at 30 s, plus 15 s | **would abort first at 45 s: must follow** |
| Proxy and server | no read timeout is configured in `infra/` or the API start | unchanged (checked by search, not run) |

### Direct comparison of the browser and API French fixtures

The browser case `fr` and the driver case `fr` use the same question (`Quel est le montant total de la facture Lumière ?`), language `fr`, scope `household_shared` and the same seeded corpus, and the browser's `max_bytes` (8192) equals the route default the driver uses. The relay rebuilds the only permitted request from question, language and sources, so a request difference is excluded by construction when the digests are equal. The one difference the code shows is not in the request: in the recorded browser run the French question followed an English one in the same session. Why it took longer than 30 s is **not known**.

### What changes (code, default off)

1. `MAX_ANSWER_DEADLINE` 30 to 45. The valid range of `BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS` becomes 12 to 45. The default is still unset (12 s, 4 s per call, byte-identical child input), nothing in Compose sets it, and the harness default stays 30. Equal to the invoice maximum but a separate table entry.
2. `document_answers.PREPARATION_SECONDS = 60`, the existing literal named so a test can hold the ceiling at least 10 s under it.
3. The driver's client timeout cap follows (45 s plus 15 s).
4. Docs: `docs/DOCUMENT_ANSWERS.md`.

Not changed: the model pin and `qwen4:` prefix, the digest check, the fixed scope and exact-rebuild gate, the relay network and no cloud path, no retry, no fallback model or endpoint, no warm-up call, keep-alive (still unset), authorization, the invoice relay and invoice bounds, the 60 s preparation life, statuses and audit. A longer deadline only lets the one existing call wait longer before the existing `unavailable`.

No migration, grant or database change; nothing awaits owner approval on a database account. Enabling the 45 s setting on the family stack awaits the owner (open question 4 below, now asked for 45 s).

### Clarifications

1. *Why 45 and not the smallest higher value?* The brief names 45 s as the finite ceiling. The 60 s preparation life leaves 15 s for validation and the release audit, which are database reads and one audit write; a test keeps the ceiling at least 10 s under the life.
2. *Why not lengthen the preparation life?* It would be a second behaviour change and also lengthens how long a stale prepared answer can be released; not needed at 45 s.
3. *Does this make the browser FR case pass?* Unknown. It lets a call that needs 30 to 45 s finish. If the host does not answer in 45 s the result is still an honest `unavailable`.

### Open questions (the owner has not answered any)

4. (Restated) Is a 45 second ceiling on an interactive answer acceptable, with the source row locks held for that long, or should a slow answer report `unavailable` sooner?
8. If the one-pass validation below shows French or any case needs more than about 30 s with the model resident, is that acceptable for the family, or does it call for the keep-alive or model decision (open questions 3 and 6)?

### One-pass synthetic validation plan (for A5; not run)

One run, exclusive lane, same head, the pinned model, cold start once, `BUTLER_DOCUMENT_ANSWER_THINK=false`, `BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS=45`, keep-alive as in the controlled run, no other setting changed:

1. `BUTLER_ANSWERS_TRIAL_STEP=probe` once, then the API `ask` step (all seven slots plus denials), then the browser step, in that order, each with `residency.txt`.
2. Record per case wall seconds, `status`, `sources_sha256` and `max_bytes`; the browser `fr` and `fr-late` cases are the ones that failed or are slowest.
3. Pass reading: every case `answered` or its expected abstention; no wall above 45 s plus the route overhead; no `answers.preparation_expired`; the relay log shows no `abandoned`; the pinned model is the only resident model before and after; `execution_allowed` false everywhere; denials unchanged (401/403, `no_sources` without a model call); the invoice relay is not started in that project.


## Follow-up t_1cf669dc: diagnose the verified 45 second timeout

The slice brief is task `t_1cf669dc`, released by A1 under standing delegation at head `11e424f1`. It is not an owner decision. It forbids raising the ceiling or repeating the same test blindly, and asks for a safe one-pass observation that separates a shared host queue, model generation latency and relay transport, and for the smallest evidence-based change. This section was written after reading the receipts and before the code.

### What the receipts show (read; nothing was run against a model)

| Fact | Source |
|---|---|
| The generation request is capped: `temperature` 0, `num_predict` 256, `num_ctx` 16384, `think` false, one request, no retry | `local_answer_transport.chat_payload` |
| API driver, resident model, head `5b57bcd`: 5 model calls took 13.64, 1.3, 2.855, 5.063 and 4.61 s; 9 of 9 slots passed | `a5-exact-trial.5HQsEq/report.jsonl` |
| API probe, model NOT resident before, no keep-alive (the relay then sends 0), head `1fd033d`: `en` answered in 2.746 s including the load; relay `chat 200 2.4s` | `controlled-cold.nZVHVW/probe` |
| Browser, same head, keep-alive 600: `en` 200 in 7.1 s, then `fr` `chat 502 timeout 30.0s` | `controlled-cold.nZVHVW/browser/relay.log` |
| Browser, head `11e424f`, deadline 45, keep-alive 600, model resident before and after: first case `en` `chat 502 timeout 45.0s` then `abandoned`; `tags 200` before it | `recorded-45s.iGPqPo` |
| Every failure so far (30, 30, 45 s) is in a browser run; no API run has failed (3 of 3 browser runs failed, 0 of 3 API runs; the API runs are 2 to 14 s) | the receipts above, `a1-trusted-browser.dd4zpS` |
| The relay's 502 is a read timeout at exactly the deadline, after `tags 200` answered at once | relay logs |
| The host runtime log (`~/.ollama/logs`) holds no request line for 19 or 20 December (the newest is 6 December), so the runtime that served these runs did not write there | search of those files |
| The host's resident list was recorded (names only) but no timing, no `context_length`, no queue information, no relay timestamps | `residency.txt`, `relay.log` |

### What can and cannot be concluded

- **Generation latency alone does not fit.** 256 tokens is the most the model may produce, and the same request shape finished in 1.3 to 13.6 s whenever it finished, including a cold load in 2.4 s. A 30 or 45 s wall for the same bounded request needs the host to have been *doing something else* or *starved*, not a model that is merely slow. That is an inference from the cap and the recorded times, not a measurement.
- **Relay transport is not indicated.** The relay answered `tags` immediately before each failing chat, rebuilt exactly the permitted request (no `refused 403`), and its 502 came at its own deadline as an upstream read timeout. A connect timeout (host not accepting) cannot be told from a read timeout (accepted, no answer) in the existing log; the relay now says which (below).
- **A shared host queue is the best fit and is NOT proven.** The lane check only refuses a *different* resident model. Another client using the same Qwen4 (for example A4) is invisible to it, and the host holds one generation at a time per loaded model, so a request behind a long generation waits. The correlation with browser runs (a lane that also runs a recording Chromium on the same machine) is equally open. Nothing recorded separates a queue from CPU/memory starvation or from a reload caused by a resident instance loaded with another `num_ctx` (which the relay's 16384 would then reload each time).
- **Why not simply a longer ceiling:** 45 s did not change the outcome, the 60 s preparation life caps any further raise below 60, and the observation below can show whether any ceiling would help.
- **No model or product-limit decision is returned yet.** If the observation shows the host itself generating slowly with nobody else using it, that is the point at which the owner's model or keep-alive questions (3 and 6) become live; today the evidence does not support an alternate profile.

### What changes (default behaviour, bounds and authorization unchanged)

1. `scripts/answers-host-observe.py` (new, read-only on the host, loopback, synthetic): the one-pass observation. Once a second it records the host's resident list (name, `context_length`, `size_vram`, `expires_at`) and how long that read took; every `--every` seconds it sends a fixed 8-token request with the relay's `temperature`, `num_ctx` and `think`, with the same keep-alive as the stack, and records the host's own durations: load, prompt, generation and whatever remains of the total (time waiting behind other work), plus generation tokens per second and time outside the host's own total. It writes `ps.jsonl`, `heartbeat.jsonl` and `summary.json` with a plain reading. It starts nothing, reads no stack or document, and sends no caller or source content.
2. `answer_model_relay.py`: a timeout line now names its phase (`timeout ReadTimeout` or `timeout ConnectTimeout`); still no caller content.
3. `answers-local-trial.sh`: the relay log is captured with `--timestamps` so a failure can be placed against the observer's clock. One flag; the script was not run or syntax-checked here.
4. `Makefile`: the observer's logic test is part of `make policy`.

No migration, grant or database change; nothing awaits owner approval on a database account.

### Clarifications

1. *Why heartbeats and not only the resident list?* The list does not show a request in flight. A heartbeat queues exactly as the stack's request does, so a heartbeat that waits while the stack is idle is somebody else's work, and one that waits only during the stack's own request is that request being slow, bounded by the measured generation speed.
2. *Does the heartbeat disturb the run?* It adds an 8-token request at the relay's context size and the same keep-alive, so it should neither reload nor evict; it can still lengthen a wait by a fraction of a second. If the stack runs with no keep-alive (the model unloads after every call), run the observer with `--every 0` (resident list only) and read the failure as inconclusive for queueing.
3. *How are the split durations read?* As the host reports them: total minus load, prompt and generation is taken as waiting behind other work; load is the host's own load or scheduling time. This split is from knowledge of the runtime and **has not been confirmed on this host**; the first recording confirms or contradicts it.
4. *Can the observation prove a cause?* It can show the host was quiet (then the stack's own request is slow or the browser lane is at fault), queued (someone else held it), reloading (check `context_length`), starved (resident-list reads slow) or generating slowly. It cannot name who the other client was; the operator must know who ran what in that window.

### Open questions (the owner has not answered any)

9. If the host is shared by Butler and the agents' own Qwen4 use, may the trial lane require that nothing else uses the pinned model during a recorded run (an operating rule), and should the family stack be given a dedicated model instance or schedule? Nothing here chooses.
10. Which resident-list or request details may be kept in a durable receipt (names, context size and timings only are recorded by the observer, never content)?

### One-pass observation (for A5; not run)

Exclusive lane, agreed with A4 that nothing else uses the pinned model for the window, same head, stack settings unchanged (`think=false`, deadline 45, keep-alive 600 as in `recorded-45s.iGPqPo`):

1. Terminal 2: `python3 -B scripts/answers-host-observe.py <absolute-dir-outside-worktree> --keep-alive 600 --seconds 300`; wait for `READY`.
2. Terminal 1: `BUTLER_ANSWERS_TRIAL_STEP=browser ... bash scripts/answers-local-trial.sh <head> <out>` once (the lane that failed).
3. Read `summary.json` against the relay log timestamps and the browser annotations, with the people who used the host in that window:

| Reading | Meaning | Smallest next change |
|---|---|---|
| Heartbeats queued before the stack's request starts | somebody else holds the host | operating rule or dedicated lane (question 9), no code change |
| Heartbeats queued only during the stack's request, speed normal | the request itself waited, not the model's speed; look at the prompt size and the browser lane | none yet; investigate the browser lane |
| Slow tokens per second, or slow resident-list reads, with nobody else active | host starvation or a slow model on this machine | owner decision on model, keep-alive or host (questions 3, 6) |
| `context_length` other than 16384 resident | each request reloads | align the context or keep the lane exclusive |
| Everything fast and the stack still times out | not the host: look at the relay and API transport with the timestamped relay log | to be decided from that log |
4. Failure reading: a case at about 45 s with `unavailable` means the host needs more than the ceiling (an owner decision, not a bug); a case ending in `409 answers.preparation_expired` means the margin is too small and the preparation life must be reconsidered; any `refused 403` in the relay log is a request defect.

## Follow-up t_98880518: align the opt-in answer context with the resident one (and reconcile onto main)

Branch engineering only; nothing merged, accepted or enabled, and no model was run by the author. This repairs Muse's routing; it is not a new model selection and not an owner acceptance. The brief is the slice brief for this task; every question the owner has not answered stays open below.

### What the receipt shows (read, not re-run)

A1 verified the observer receipt `durable/receipts/spec116/host-observed.QwVrJW`:

- The host's resident list for the pinned model alternated between `context_length` 65536 and 16384. The relay (and the observer's own heartbeat) send `num_ctx` 16384, so whenever another client held the model at 65536 the next 16384 request made the host reload it.
- Measured load or reload: 42.294 s and 8.933 s. Three 8-token heartbeats got no answer within 60 s. The relay logged `chat 502 timeout ReadTimeout 45.1s` while the pin lookup (`tags 200`) succeeded.
- When calls succeeded: generation 44 to 49 tokens/s and low observed queueing.
- Resident size from `ps.jsonl`: 22,052,517,968 bytes at 65536 and 21,985,901,935 bytes at 16384 (both fully in VRAM), a difference of about 66.6 MB. That is this model on this host, as measured.

### What can and cannot be concluded

Context churn is the strongest concrete lead: a 9 to 42 s reload on a 45 s ceiling fits the failure, and the observer's own heartbeat added 16384 requests to the churn. It is **not** a proven explanation for every stall: heartbeats unanswered for 60 s are not explained by a reload alone, and nothing shows who held the host. The change below removes one named cause; it does not claim the timeout is fixed. Stability is to be shown by one recorded synthetic browser run in A5 with the observer.

### What changes (default off; bounds and authorization unchanged)

1. A fourth answers-only option, `BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS`, unset by default. Unset keeps `num_ctx` 16384 and everything above exactly (the trial stays a 3-element value and nothing new reaches the child). Set, it must be exactly `16384` or `65536` (five ASCII digits; anything else is refused at settings, relay start, the transport child and the relay's exact-request check). `65536` is the context the host already holds resident; no other size is selectable, so this cannot enlarge the context beyond what the host already runs.
2. When set, the validated value is sent as `options.num_ctx` by the API transport and rebuilt by the relay; the relay still refuses any body that is not identical to the rebuilt request. Setting only the context counts as setting an option (the one generation may use the remaining deadline, as for the other options).
3. The invoice profile is independent: its tuple, bounds and `num_ctx` 16384 are unchanged, and the invoice path refuses a context option.
4. Kept: input caps (16,384 byte child input, 8,192 byte source budget, 32 KiB request), output caps (`num_predict` 256, 32 KiB response), model and endpoint pin, the 45 s maximum deadline, the `think` rule, one generation slot, no retry or fallback, fail closed.
5. Compose passes the variable to the API and relay; `scripts/check_repository.py` pins it; the trial shell validates, passes and records it in `run.txt`; the host observer takes `--context` (default 16384) for its heartbeat and its churn reading, so it no longer pushes 16384 onto a host holding 65536.
6. `origin/main` at `21563ab` (PR #159) is merged into this branch as a merge commit, so earlier commits and the evidence naming them keep their identities. The merge was clean and changes no Spec 116 file.

### Memory and operating limits

- The receipt measures about 66.6 MB more resident memory at 65536 than at 16384 for this model on this host. Aligning therefore adds about that much to a model the host already holds at 65536; this is a measurement, not a guarantee for another model or host. The observer records `size` and `size_vram` for A5 to confirm.
- The relay container limits (128 MiB, 32 pids, read-only root, all capabilities dropped) are unchanged: the context is a number in a request, and the relay holds no KV cache.
- Operating rule, not enforced by code: 65536 is meant to match a host whose resident instance is already 65536. If another client later holds the model at a different context, the churn returns. An isolated inference lane (a separate model instance or runtime for Butler) would avoid sharing; it needs a second resident model or runtime, which the brief does not authorise and host memory may not allow, so it is **proposed, not built** (question 11).
- The global host settings, other workers' models and Hermes contexts are not touched; nothing is unloaded; no live access is enabled.

### Clarifications

1. *Why not make 65536 the default?* The brief keeps the short-context defaults and aligns only an explicit bounded profile.
2. *Why only two values?* A free number could cause the very reload this avoids, and larger contexts cost memory nobody agreed to.
3. *Does a matching context guarantee no reload?* No. It removes the mismatch the receipt shows; a keep-alive expiry, an eviction by another model or another client's different context can still reload.
4. *Migration or grants?* None; nothing awaits owner approval on a database account.

### Open questions added (the owner has not answered any)

11. Should Butler's answers get an isolated inference lane (separate model instance or runtime) instead of sharing the host's resident instance, accepting the extra memory? Nothing here builds one.
12. Is 65536 the context the owner wants kept resident for this model, or was it incidental to another worker's settings?

### One-pass synthetic validation (for A5; not run)

Exclusive lane agreed with A4. Same head, `BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS=65536`, `think=false`, deadline 45, keep-alive 600:

1. `python3 -B scripts/answers-host-observe.py <dir outside the worktree> --keep-alive 600 --context 65536 --seconds 300`; wait for `READY`.
2. `BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS=65536 BUTLER_ANSWERS_TRIAL_STEP=browser ... bash scripts/answers-local-trial.sh <head> <out>` once.
3. Stable means: `ps.jsonl` shows one `context_length` (65536) throughout, no heartbeat load above 5 s after the first, and the browser case answers inside the deadline with a validated citation. Anything else is reported as it is, including a stall that is not a reload.

## Follow-up: relay slot is released before the caller is answered (task t_8f00e0c8)

The slice brief is task `t_8f00e0c8`, released by A1 under standing delegation at base `7217a88`. It is not an owner decision. This section was written after reading the failing test and the handler, before the code.

### Clarifications

- Failing test on exact main (A1 verified Foundation CI 50616758632): `test_a_generation_past_the_deadline_is_refused_and_frees_the_slot` sees a 502 and checks the slot at once.
- Observed in `Handler.do_POST`: the failure branch did `return self.reply("chat", 502, ...)` inside the `except`, so the reply was written before the `finally` that releases the slot had run. A caller could read the 502 and find the slot still held. The success path already released before replying. This is a real ordering race, not only test timing; the test was right to expect a free slot.
- Ordering under this spec: the slot is held from acquisition until the upstream call has ended (its client and stream are closed by the `with` block in `Relay.call` before any exception reaches the handler), and is released exactly once, before any chat reply (success, 502 or abandoned caller). Refusals before acquisition (403, 503) never held the slot.
- Unchanged: limits, auth, local pinning, deadline, status codes, the one slot, the exact-rebuild gate, no global Ollama change.

### What changes

1. `answer_model_relay.py`: the failure branch records its log note, the `finally` releases, then the 502 is sent. No other behaviour changes.
2. `test_answer_model_relay.py`: three deterministic tests: slot free at reply time on success and on timeout, and the next request after a timeout is served; the slot stays held (503 to a second call) while the host is still generating; an abandoned caller still releases once (a second release raises on the bounded semaphore).

### Migrations and grants

None. Nothing awaits owner approval.

### Open questions

Every earlier open question stays open and unanswered by the owner; this slice adds none.
