# Spec 115: bounded document passage retrieval and exact cited answers

DOC-02 / S4 of the family alpha. Builds on [spec 053](../053-scoped-document-answers/spec.md) and changes only the ranking phase of the document answer prepare step. Synthetic data only. This document claims no gate acceptance, no model-quality result and no status change.

## Source of this contract

The contract follows the slice brief proposed by the A8 planner and reviewed by A1 for MVP scope, at `main` 93d4a6c. The brief was released by standing delegation. It is not an owner decision. The A5 test plan `t_8108721d` was corrected by A1 (the `synthetic_answer_model` is an internal scripted fixture, not Qwen4 and not a service on an exposed port); this document follows the code as it is.

## Before this slice

`document_answers.prepare` kept rows that pass `documents.visible`, `state == active` and `reviewed`, scored whole-document substring matches of up to eight terms, kept three documents and quoted the first matching eight-line window of each. Accents were not folded (a question with `cafe` missed `café`), a late relevant passage in a long document was found only if it was the first match, and one document could never contribute more than one passage.

## What changes

Only the ranking phase. In `app/document_answers.py` the new `select_sources()` replaces the inline loop; the ranking itself is the pure module `app/document_retrieval.py` (no database, no network, no state).

1. **Candidates** are the rows already allowed by `documents.visible(user, scope)`, `state == active`, `reviewed`, non-empty text, newest first then by id, at most 200 documents (201 are read to detect the cap) and 4,000,000 characters in total, 20,000 lines per document. The response says whether the cap applied (`retrieval.capped`) and the audit records the candidate count and cap flag. Nothing beyond the cap is read. No index, cache or table is added; every question ranks from the current rows again.
2. **Terms**: at most eight distinct terms. Matching form: Unicode NFKD, case-folded, combining marks removed (`café` = `cafe` = `CAFÉ`), one trailing `s` removed from words of five or more letters (not `ss`: `invoices`, `facturas`, `factures`). The English, French and Spanish stop-word list of spec 053 is kept, folded, and extended with a few interrogatives (`do`, `does`, `where`, `combien`, `cuánto`, …). Matching is by whole token, not substring (`total` no longer matches `subtotal`; numbers such as `123.45` match as `123` and `45`).
3. **Passages**: a window starts at a line holding a term and spans at most four lines (fewer at the end of a document). A window qualifies if it holds at least `needed(n)` distinct terms: one for questions of one or two terms, two for three to five terms, three for six to eight terms. Per document the best non-overlapping windows are kept, at most three.
4. **Order** (a total order, so the same inputs give the same output regardless of read order): round (every document's best passage before any second passage), then distinct terms, then terms that match with their original accents (`café` ranks the accented text above the unaccented one), then document id, then line.
5. **Selection** takes passages in that order up to eight. After each addition the whole serialized `sources` list is measured; a passage that would exceed `max_bytes` (1024 to 8192, the existing hard cap) is skipped and a later, smaller one may still fit. If at least one passage matched and none fits, the answer is the existing `413 answers.context_limit`. Source numbers are `1..n` in selection order.
6. **Locking and identity**: the chosen documents are then locked with `FOR SHARE` using the same visibility, active and reviewed conditions and rebuilt from the locked rows; any difference from what was ranked returns the existing `409 answers.sources_changed`. Preparation audit, dispatch re-authorisation, source rebuild at dispatch, release re-check and expiry are untouched.
7. **Quotations** are rebuilt by the existing `evidence()` and `validate_selection()` from the stored text: identical text, line range and page spans. Folding never reaches an emitted quote.
8. **Selector**: it still receives only the candidate passages and may only choose line ranges inside them, at most five passages. Abstention (`insufficient`, `conflicting`), a malformed reply or an unavailable model keep their existing outcomes. Source text is untrusted data: it can only influence ranking by containing words, never by instruction.

Existing contracts kept: route, request, scopes, statuses (`source_only`, `no_sources`, `answered`, `insufficient`, `conflicting`, `unavailable`, `invalid_answer`), HTTP codes (401/403 for unauthenticated or unauthorised, 409 for stale preparation or changed sources, 413 for the budget, 429 for the rate limit), audit without question or source text. Additive only: a `retrieval` object (`candidates`, `capped`) in the response, `candidates` and `capped` in the audit metadata.

Client: the web parser accepted at most three sources, each from a different document; it now accepts eight, and rejects only a second source with the same document and line range. The answer panel's help text describes the new behaviour. No other screen changes.

## Local-model configuration for the proof (specified here, not enabled)

A separate, default-off answer profile for Qwen4. It uses the existing answer settings and adds none:

| Setting | Value |
|---|---|
| `BUTLER_DOCUMENT_ANSWERS_ENABLED` | `false` unless the operator sets `true` for one trial |
| `BUTLER_DOCUMENT_ANSWER_MODEL` | the exact Qwen4 tag the operator pins |
| `BUTLER_DOCUMENT_ANSWER_DIGEST` | the exact 64-hex digest of that tag |
| `BUTLER_OLLAMA_URL` | an address accepted by `local_runtime_address` |

The adapter already checks the local manifest for that tag and digest before and after the call, sends no tools, no stream and no credentials, and unloads afterwards. This slice picks no tag or digest and downloads nothing. Which tag and digest count is the owner's decision (open question 2).

### Can the existing answer transport reach local inference in Compose? No.

Findings from the repository (not from running Compose):

- The answer transport talks to `BUTLER_OLLAMA_URL` (default `http://host.docker.internal:11434`).
- In `infra/core/compose.yml` the `api` service joins only the `app` and `data` networks, both declared `internal: true`. It has no host-facing network and no `extra_hosts`. A host runtime is therefore not reachable from the API container as shipped; only the loopback fixture of `answers-synthetic.override.yml` is (it shares the API's network namespace).
- The invoice route solves this with a dedicated `invoice_model_relay` on its own internal network plus a host-facing network, started by the opt-in `invoice-drafts` profile. It is invoice-only by construction (pinned invoice model, one rebuilt request). Reusing it for answers would give answers a privilege it was never reviewed for, and is refused here.

### Smallest separately reviewed connection (proposal, not built, not enabled)

An `answer_model_relay` service in its own opt-in profile and override file, a sibling of the invoice relay and sharing nothing with it:

- **Allowed operations**: `GET /api/tags` for the one pinned answer model, and `POST /api/chat` whose body equals the single request `local_answer_transport.chat_payload()` builds for the `answers` task (fixed options, no tools, no stream, `keep_alive` 0). Everything else is refused.
- **Payload bounds**: request at most 16,384 bytes, response at most 32,768 bytes, the existing 12-second wall clock, one generation at a time.
- **Isolation**: its own internal network shared with the API only, its own host-facing network for the relay alone, no published port, read-only root, all capabilities dropped, `no-new-privileges`, small pid and memory limits, no environment beyond the pin. The API gets one new internal network, not egress. A new API setting for the relay address (the existing `BUTLER_OLLAMA_URL` validator would need an exact-address allowance as the invoice one has).
- **Not allowed**: the invoice model, any other tag, cloud addresses, credentials, a shared inference slot with the invoice relay.

It needs its own review (including the repository policy check that today lets only the drafting profile define a relay) and the owner's decision before anything is enabled. Until then the Qwen4 answer proof cannot run in the production-like Compose setup, and the Mini trial below can use only a host-direct run of the API.

## Database changes

None. No migration, grant, table, index or audit event type is added; the two new audit metadata keys use the existing `answers.*` events. So nothing awaits owner approval on that account. (If a later slice wants a persistent index it would need a migration, and that is the owner's decision.)

## Test plan and levels

| Level | What |
|---|---|
| Unit, pure (`test_document_retrieval.py`) | folding both ways, plural, stop words, term cap, needed-term table, accent exact-first, late passage, decoy, no match, total order under shuffled input, passage size/overlap/per-document cap, candidate cap, hostile text as data |
| API on SQLite (`test_document_answers_retrieval.py`, existing `test_document_answers.py`, `test_documents_isolation.py`) | eight passages across four documents with exact quote reconstruction, accent finding without altering text, decoy/no match with no model call, hard byte cap for four budgets, determinism, hostile text and out-of-range selector range, abstention and malformed output, selector choosing a later candidate, a chosen source updated, forgotten, unreviewed or moved out of scope between ranking and locking (409 `answers.sources_changed`, no sources, no model call, added after A4's review); existing stale revision, configuration, expiry, audit failure, private/shared/revoked cases |
| Frontend unit | eight sources accepted, nine and duplicates rejected |
| Real PostgreSQL (written; not run by the author, see convergence.md for the later A5 report) | `test_candidate_authorization_and_account_isolation_on_real_postgres`: private, shared, unreviewed and forgotten rows with one unique term; creator, a second member with the same private grant and a revoked member; plus the existing restricted PostgreSQL answer tests |
| Browser | no new test; the existing `answers.spec.ts` was not run |
| Local model | none. The scripted fixture is not Qwen4 |

## Mini trial protocol (for A5, not run here)

Synthetic only, host-direct API on the isolated Mini candidate, answers disabled unless the trial turns them on. Upload at least four synthetic reviewed documents (French, Spanish, English, one with accented and unaccented spellings of the same word) with the answer in a late passage of two of them and a decoy in a third; ask one question per language through the real route. Pass if the source-only response lists passages from several documents with exact quotes and page/line spans, and the no-match question returns `no_sources`. Record elapsed time. No Qwen4 claim without the separately reviewed connection and the pinned model.

## Clarifications

1. *Why not SQL for the match?* Accent folding is not portable between PostgreSQL and the SQLite test database, and a database extension would be a migration. Folding happens in the application over a capped candidate set instead.
2. *Why does a question of two terms need only one?* An existing isolation test expects a document holding one of two terms to qualify; the stricter rule starts at three terms, where it removes the common-word decoy.
3. *Why four lines?* Short enough to quote, long enough for a label and its value. It is a constant (`WINDOW_LINES`), not a setting.
4. *Why can one document appear several times?* The brief asks for six to eight passages across documents. A document's second and third passages come after every document's best one.
5. *Why is the selector still limited to five?* Its output schema and the 8 KiB answer cap are unchanged; the retrieval list may be larger than what the selector cites.

## Open questions (the owner has not answered any)

1. Is the 200-document / 4-million-character candidate cap acceptable for the family alpha, or should a larger archive need a persistent index (which needs a migration)?
2. Which Qwen4 tag and digest are the answer pin, and may the proof share the host runtime with invoice drafting?
3. Is the `answer_model_relay` proposal acceptable as the connection, or should the API be given a different local route?
4. Should the selector be allowed to cite more than five passages now that up to eight are offered?
5. Is one trailing-`s` plural fold enough for French and Spanish, or should a language-specific stemmer be reviewed?
