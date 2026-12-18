# Plan: spec 113

The smallest change that makes the three invoice-only options explicit, validated once and identical on every hop.

1. `app/local_answer_transport.py`: `invoice_trial()` (single validator; unset means think not sent, keep-alive 0, deadline 12; bounds 0..1800 and 12..45); `chat_payload(..., trial)` adds `think` only when set and uses the keep-alive; `select_passages(..., trial)` uses the deadline; `main()` accepts `trial` for the invoice task only.
2. `app/config.py`: three optional settings, blank means unset, validated by `invoice_trial()` at start-up.
3. `app/answer_adapter.py`: the invoice profile gains the validated options as a fifth element; the child receives `trial` on stdin for the invoice task only; the parent kill timeout equals the deadline. The answers profile is untouched (four elements, 12 seconds).
4. `app/invoice_model_relay.py`: reads the same options from its own environment (refuses to start on invalid values), rebuilds the allowed request with them, and uses the deadline for its upstream call.
5. `infra/core/invoice-drafts.override.yml`, the reviewed pin in `scripts/check_repository.py` and a note in `infra/core/README.md`: three pass-through variables for the API and the relay. No new service, port or network.
6. `invoice_draft.py` needs no change: the plan already compares the whole invoice profile before dispatch and release.
7. Correction after the integration review (head `50c4319`): `invoice_option()` is the single parser for API settings and relay environment (exact `false`, one to four ASCII digits), replacing pydantic's lax parsing; `frontend/src/invoice-draft.ts` `localDraftSetup()` derives the browser deadline as the server deadline plus 8 seconds from the build argument `VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS` (blank or invalid keeps 20 s), passed through `frontend/Dockerfile`, the Compose `web` build argument and the reviewed pin in `scripts/check_repository.py`. The screen's abort and manual fallback are unchanged.
8. Tests in `backend/tests/test_invoice_trial_options.py` and `frontend/src/invoice-draft.test.ts`. Existing tests stay unchanged and must still pass; they prove the unset behaviour.

Risk: the browser build argument could differ from the server deadline: a smaller one gives up early and shows manual review, a larger one waits after the server has ended the call; neither changes a request. The API and relay environments could be set differently. The effect is a refused request (403, shown as `unavailable`), never a different request. The status and decision records are updated in the A6 step.
