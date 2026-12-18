# Spec 113: bounded invoice drafting options for the family alpha

DOC-02, Gate 7. Builds on [spec 082](../082-mvp01-local-invoice-drafting/spec.md) and changes nothing else about it. Synthetic data only. This document claims no gate acceptance, no model-quality result and no status change.

## Source of this contract

The contract follows the slice brief proposed by the A8 planner and reviewed by A1 for MVP scope, on verified `main` at `2fcc53b`. The brief was released by standing delegation. It is not an owner decision. The A5 planning receipt `t_756583c6` is superseded by the brief where it misstates the API and settings; this document follows the code as it is.

## Existing evidence and what it does not show

One authenticated invoice probe through the existing application relay reached the pinned Qwen4 runtime, returned `unavailable` after 12.046 seconds with no suggestions, and the manual review still saved. That matches the shared 12-second transport deadline. It does not show where the time went (model load, prompt processing or generation) and says nothing about model quality. No claim here depends on it.

## Existing behaviour that stays

- `POST /api/v1/invoices/{id}/draft` is unchanged: same request, same authority and revision checks, same statuses. A success is `drafted` with suggestions that Butler built from its own saved candidates; the model only selects references.
- Manual review stays available on every other outcome (`unavailable` for timeout, busy or unreachable runtime, `invalid` for malformed output, refusal or any reference outside the saved candidates, `abstained`, `disabled`, `no_candidates`). No new fallback flag or watchdog is added.
- Single generation slot (one transport per API process, one generation in the relay), exact local manifest and model tag pin re-checked around the call, no tools, no streaming, no cloud fallback, no new egress or published port, no change to assistant permissions or to the document-answer path.
- Context, output and response bounds stay: `num_ctx` 16384, `num_predict` 256, temperature 0, 32768-byte response limit.

## What changes

Three optional server settings and one optional build-time browser setting, **invoice drafting only**. All unset means exactly the spec 082 request and deadlines, including the 20-second browser deadline.

| Setting (API and relay) | Unset | Accepted | Effect |
|---|---|---|---|
| `BUTLER_INVOICE_DRAFT_THINK` | field not sent | exactly `false` | sends `"think": false` |
| `BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS` | `keep_alive` 0 (unload afterwards) | whole seconds 0 to 1800 | sends that `keep_alive` |
| `BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS` | 12 | whole seconds 12 to 45 | transport and relay wall-clock deadline |

A blank value (Compose passes one for an unset variable) is unset. Anything else stops the API (settings validation) and the relay at start-up: `true`, `0`, `no`, `off`, `False` and every other spelling of `think` except the lowercase word `false`; for seconds anything but one to four ASCII digits (a duration string, a sign, a decimal point, an exponent, an underscore, non-ASCII digits) and any value outside the range. Surrounding whitespace and leading zeros are tolerated by both. The API and the relay parse with the same function, `invoice_option()`, so they cannot disagree on a form.

One shared parser, `invoice_option()`, and one shared validator, `invoice_trial()`, both in `app/local_answer_transport.py`, are used in all four places, so they cannot disagree:

1. **Application** (`config.py`, `answer_adapter.invoice_configuration()`): validated settings become a fifth element of the invoice profile. The prepared plan compares the whole profile again before dispatch and release, so a changed option withholds output as any profile change does.
2. **Child adapter** (`answer_adapter._select`, `local_answer_transport.main`): the options travel on stdin as `trial`, accepted only for the `invoice` task and only if valid; the parent kill deadline equals the validated deadline (12 when unset). The document-answer task cannot carry options.
3. **Relay** (`invoice_model_relay`): reads its own environment, rebuilds the one allowed request with the same builder and refuses any body that differs, including a different `think` or `keep_alive`. A caller never supplies the options. Its upstream wall-clock deadline is the same validated value.
4. **Deadlines**: the 60-second preparation lifetime of spec 082 outlives the longest deadline (45 s) with 15 s of margin for authorisation and release. No proxy timeout for the route is configured in this repository. The web client does set a deadline of its own for the opt-in local draft call (`localDraftSetup()` in `frontend/src/invoice-draft.ts`; the screen aborts the request and offers manual review when it fires). It is the server inference deadline plus a fixed 8 seconds for the authority transactions around the call:

| Server deadline | Browser deadline |
|---|---|
| unset or 12 s | 20 s (as before this slice) |
| 30 s | 38 s |
| 45 s | 53 s, inside the 60 s preparation lifetime |

The browser does not read the server's setting. The operator sets the build argument `VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS` to the same value (Compose `web` build argument, `frontend/Dockerfile`). It is parsed as whole seconds from 12 to 45; blank or anything else keeps 20 s, so a bad value never lengthens the wait. If the two are set differently the effect is a browser that gives up early (shows "No draft arrived in time" and manual review) or a server that has already ended the call; never a different request. The sample drafter (10 s, no model) and the document-answer path are unchanged.

Compose: `infra/core/invoice-drafts.override.yml` passes the three variables to the API and the relay and the browser build argument to `web`, all with blank defaults, and the reviewed profile pin in `scripts/check_repository.py` lists them. No new service, network, port or volume.

## Safe metadata

Nothing new is logged. The relay still prints only route and status. Audit rows are unchanged (identifiers, revisions, field names, line numbers, outcome, model tag and digest); the options are not added to them. Wall-clock and load/inference timings for the Mini trial are measured by the trial operator outside the application.

## Not changed

The strict relay payload, the local-only controls, schema and migrations, permissions, global Ollama settings, model ownership and the model tag or digest, cited-answer wiring, the document-answer path, production, accepted walkthroughs, the final model choice, separately pinned experimental profiles and owner acceptance. No migration or database grant is involved, so none awaits owner approval.

## Trial protocol (for A5, not run here)

On the isolated Mini candidate only, with the pinned Qwen4 and the committed synthetic invoice fixture: one cold and one warm request through the real route with current authenticated review and revision inputs. Confirm the effective options from the request actually sent and residency from the runtime's own process listing (an omitted `think` proves nothing about thinking; `keep_alive` 0 cannot show warm residency). Record wall-clock, available load and inference timings and peak memory. A timeout is a recorded failure, not a pass. Do not compare whole-response hashes or require identical suggestions between the cold and warm runs. No relaunch loop. In-app exact-citation evaluation is a separate slice. No alpha acceptance follows from this slice.

## Clarifications

1. *Why only `think: false`?* The brief asks to make `think=false` possible. Enabling thinking is a different trial and is refused.
2. *Why a 12-second minimum deadline?* The brief asks for "up to 45 seconds". A deadline shorter than today's is not requested, and the manifest checks share the same clock.
3. *Why not store the options in the audit?* The audit contract of spec 082 is unchanged; the options are an operator setting visible in the deployment environment.
4. *Does a 30-minute keep-alive widen anything?* It keeps the pinned model resident in the host runtime for that long after a draft. It adds no access. Evidence already sent to the local runtime cannot be recalled, as in spec 082.

5. *Why a build argument and not an API field for the browser deadline?* The draft reply and session carry no settings, and adding one changes the API contract that this slice keeps. A build argument is opt-in with the prototype and local-draft build flags and defaults to the previous 20 seconds.
6. *Why were the API and relay forms aligned?* The integration review found that the API's lax boolean and integer parsing took forms (`0`, `off`, `1.0`) that the relay refused, so such an API would start and then have every request refused. Both now use one parser. The relay no longer accepts `False` or `FALSE`, which the contract ("exactly `false`") never allowed.

## Open questions (the owner has not answered any)

1. Are the 30-minute keep-alive and 45-second deadline acceptable beyond the disposable alpha trial, or only for it?
2. Should the options be recorded in the audit event in a later slice?
3. Which Qwen4 outcome, if any, counts toward Gate 7? This slice proves no model quality.