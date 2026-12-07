# Spec 082 — Local invoice draft preparation

The owner asked for an invoice flow usable with real invoices and local AI drafting. The first implementation slice tests the grounding rule and local capability with published synthetic inputs. Spec 081 still defines the separate, synthetic-only folder adapter.

## Contract

- Drafts are suggestions for the signed-in invoice owner. A source must be readable under current authority, reviewed and bound to the exact document and invoice review revisions. Refresh authority and the source before rendering a delayed result.
- The model receives only bounded candidate evidence from the current invoice through a separately configured, digest-pinned local profile. Candidate text is data. The model can select a candidate or abstain. Unknown, unsupported and ambiguous fields remain for manual review.
- Butler constructs each suggested value and line from its own extraction, never the model's generated text. An unexpected or out-of-range reference rejects the response. A selection does not change the invoice review, plan or filing.
- No network transfer outside the private installation. No model tools, cloud fallback, payment, folder authority or logging of invoice contents. Keep manual decisions and an explicit, separate filing action.

## API and interface contract (step 2)

- **Profile.** `BUTLER_INVOICE_DRAFTS_ENABLED` defaults false. Enabling needs its own `BUTLER_INVOICE_DRAFT_MODEL` and exact 64-hex `BUTLER_INVOICE_DRAFT_DIGEST`, with its own `BUTLER_INVOICE_DRAFT_URL`, which accepts the local runtime addresses or exactly `http://invoice-model-relay:11434`. The document-answer settings never enable it and cannot name the relay. The base Compose files pass none of these.
- **Model route (Compose).** `invoice-drafts.override.yml` adds one internal network to the API. The relay exists only with `--profile invoice-drafts` and refuses to start without enabled drafting and an exact pin. It listens on the internal network only, publishes no port and has a fixed upstream, `host.docker.internal:11434`. It answers `GET /api/tags` with the pinned local GGUF entry only, and `POST /api/chat` only for Butler's own invoice request shape (pinned model, fixed system text, schema and options, at most six lines of 256 characters, no tools, no streaming), rebuilt before forwarding, one at a time, after re-checking the digest. Everything else is refused. **Residual:** the relay container, unlike the API, sits on a non-internal network and therefore has network-level egress; only its code limits where it connects. A host runtime reachable through `host.docker.internal` is required (verified on Docker Desktop, macOS; not on Linux Engine).
- **Request.** `POST /api/v1/invoices/{id}/draft` takes `scope`, `expected_document_revision` and `expected_review_revision`, all required. Only the current owner of the source and its review, with current session, CSRF and scope grant, may ask. The source must be eligible and the review a current `draft`, with saved candidates identical to a fresh extraction. 30 requests per user per 15 minutes.
- **Evidence.** Candidates follow the [spec 056](../056-invoice-review/spec.md) labels and formats; the offered line is quoted exactly and the value is Butler's canonical reading of it. At most one line per field: a single supported candidate. A truncated scan offers nothing, because a conflicting line may be missing.
- **Order.** (1) Authorize, bind, commit a preparation audit. (2) Re-authorize and re-bind in a new transaction. (3) Run the bounded local transport (12-second kill deadline, within which the one invoice generation call may use the remaining time; one transport per API process shared with document answers, busy is refused) outside any transaction. (4) Re-authorize and re-bind, ground the selection, commit the release audit, then respond. Any change of owner, grant, session, source, review, candidates or profile, or a 60-second expiry, withholds output and records `invoices.draft_withheld`.
- **Locks.** Unlike document answers, no row lock is held during inference, so manual review, correction, forgetting and revocation are never delayed. Evidence already given to the local runtime cannot be recalled.
- **Response.** `disabled`, `no_candidates`, `unavailable` (including busy and timeout), `invalid`, `abstained` or `drafted`; only `drafted` carries suggestions, and `execution_allowed` is false. Nothing is stored. Audit holds identifiers, revisions, field names, line numbers, outcome and model tag and digest, never values or quotations.
- **Interface.** The one-screen prototype uses the local provider only in a build with both `VITE_BUTLER_INVOICE_PROTOTYPE=1` and `VITE_BUTLER_INVOICE_LOCAL_DRAFT=1`; otherwise defaults are unchanged. Suggestions appear on undecided fields, each accepted by the owner. Saving the review and plan, and filing, remain separate manual actions.
- **Data and migration.** No schema change, stored draft or new export. Nothing leaves the private installation. This adds no real-PDF allowlist entry and activates no installation.

## Extractor version and rollback

- The wider extraction rules and `invoice-labels-v2` are not behind `BUTLER_INVOICE_DRAFTS_ENABLED`: they apply to every installation.
- Records saved as `invoice-labels-v1` stay readable. Drafting is refused for a current v1 draft until it is saved and reset, or the document is revised.
- Rolling back to a build that only knows v1 leaves v2 reviews unreadable in the web interface.

## Implementation and verification sequence

1. Implement and test deterministic candidate dispatch and response grounding. Try the preinstalled model locally on synthetic examples without enabling a service.
2. Connect a default-disabled API with current owner/revision checks, bounded execution, audit and a manual fallback in the existing one-screen UI. Validate wrong-owner and stale/revoked access on disposable PostgreSQL, including changes while inference is running.
3. Separately design and review the private folder adapter. Preserve exact-original checks, destination authority, no-overwrite publication, idempotency, and restore fencing. Financial or identity data and locations must stay out of public evidence. Test on synthetic PDFs before any authorized private installation trial.
4. Only after independent review and deployed local-only checks, rehearse a real invoice within the private installation. Do not send it to cloud agents or use it for model grading. Owner acceptance records the exact environment and scope.
