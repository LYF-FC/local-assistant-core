# Spec 120 (provisional number): restart-safe background OCR, isolated 12-page candidate

**The number 120 is provisional until the A8 task `t_b85a42e8` confirms it.** Synthetic data only. No activation, no family data, no provider, model or connector change, no deployment. This document claims no gate acceptance and no status change; the master, decision log, register and generated views are updated in the A6 step.

**State: written before the code (design); the implementation follows on the branch `codex/beta-s1b-background-ocr` (base and expected head `c677e5c488c26c80e04f1d4c11ab7923288632da`). `convergence.md` says what was built and tested. Nothing here is merged, applied to any database, activated or accepted.**

## Source of this contract

- **The slice brief** is task `t_c5fa8bf8`. It comes from the slice planner and was released by standing delegation; it is not an owner decision. It points at two records, both read for this spec:
  - `owner-approval-2026-12-22.md` (Muse handoff receipts). It says that on 22 December the owner replied "I approve the decisions." to the A1 recommendation. **D1** approves 12 pages for a synthetic, isolated candidate and for upload-to-result validation on the Mini; the deployed family installation and the existing synchronous OCR path stay at two pages; refusal and copy-protection policy stay; operational budgets are derived from candidate evidence; the 1.5-second proposal and the timing extrapolations carry no approval. **D2** approves a dedicated restart-safe `ocr_jobs` migration at the next free revision (expected 0056) with bounded grants, committed claims, resume/reconcile and fenced retries, keeping the old jobs and the authorization outbox separate. Implementation and synthetic validation are authorized; activation, family data, final resource settings, model changes and owner acceptance of the β are separate. I did not see the owner's original reply, only this record; I quote it and add nothing to it.
  - `claude-handoff.md` (same folder). The record above supersedes its approval header and its timing extrapolations (the task says so). What I kept from it: additive and feature-gated, the synchronous path unchanged, synthetic fixtures only, refusal semantics unchanged, no silent truncation.
- The tree is at GitHub main `c677e5c` as the task states (the handoff was written at `f966f15`).
- Observed baseline (not a target): A5 run 1020 measured worker-only medians of 0.172 s (one page) and 0.331 s (two pages) on a reused container and saw the three-page refusal. It excludes startup and the application path. **This spec derives no time budget from it** and extrapolates no 12-page time.

## Problem

Explicit OCR (spec 052) runs inside the extract request, is limited to two pages and an 18-second deadline, and holds the API request open. A longer scan cannot be recognized without a longer request. The owner approved testing whether a background job, restart-safe in the database, can handle up to 12 pages in an isolated candidate, without changing the deployed behaviour.

## Behaviour

### Feature gate (default off, isolated)

`BUTLER_OCR_BACKGROUND_ENABLED` (default false). It may be true only when `BUTLER_ENV` is `development` or `test`; any other environment (`family_alpha`, `staging`, `production`) with the flag set makes the application refuse to start. With the flag off the status route answers `enabled: false`, the other two routes answer 404 `documents.ocr_background_disabled`, the worker refuses to start, and nothing else differs. The deployed family stack neither sets the flag nor runs the worker.

### Unchanged

The synchronous path (`POST /api/v1/documents/{id}/extract`, `mode: "ocr"`): two pages, 18-second deadline, the label "Run OCR (up to 2 pages)", the `OCR1` parser request, the page caps in the API validator and in the PDF worker. Upload, native text extraction (12 pages), original download, copy-restriction handling (`encrypted` stays an honest refusal), quotas (8 MiB original, 64 MiB retained, 50 versions, 32,000 characters), review reset, citations and forgetting are unchanged.

### New routes (all `POST`, owner only, same session, CSRF and scope authority as other document writes)

- `POST /api/v1/documents/{id}/ocr-jobs` body `{scope, expected_revision}`: queue one background OCR of the current revision of a PDF. 201 with the job. If a job for the same revision is already queued or running the answer is that job (200, `replayed: true`). Refusals (fixed audit event names, no value echoed): not owner 403; unknown 404; forgotten 410; not a PDF 409 `documents.pdf_required`; stale `expected_revision` 409 `documents.revision_conflict`; version cap 409 `documents.version_limit`; a job for another revision active 409 `documents.ocr_job_active`; queue full 409 `documents.ocr_queue_full`; feature off 404.
- `POST /api/v1/documents/{id}/ocr-jobs/status` body `{scope}`: `{enabled, limits, jobs}`; `jobs` are the newest five jobs of the document (state, attempts and maximum, retries and maximum, reason, outcome, pages, source and result revision, created/updated/next-attempt/finished times, the job's `revision` fence, `can_retry`). No text, hash or path.
- `POST /api/v1/documents/{id}/ocr-jobs/retry` body `{scope, job_id, expected_job_revision}`: put a `failed` job back in the queue (attempts reset, retries + 1, at most three retries). The fence makes a repeated or stale click a 409 `documents.ocr_job_conflict`, never a second job.

### Job life

States: `queued`, `running`, `succeeded`, `failed`, `cancelled`. Every change adds one to the job's `revision` (the fence).

1. **Claim, committed first.** A worker pass takes the advisory claim lock, reaps expired running jobs (below), refuses to claim while any running job holds a live lease (concurrency 1), then locks the owner, the document and the oldest due queued job, in that order. The advisory claim lock is always taken first (queue writes take it before the owner and document locks too), so a queue write and a claim cannot wait on each other. It re-checks: owner active, scope still granted, document active, document revision equal to the job's `source_revision`. A failed check ends the job `cancelled` with a fixed reason (`owner_unavailable`, `scope_unavailable`, `source_changed`). Otherwise it sets `running`, attempts + 1 and a lease, and **commits** before any parsing. The worker keeps the new fence.
2. **Parse outside any transaction.** The worker reads the original bytes of exactly `source_revision` and asks the PDF worker for background OCR (`OCR2`, up to 12 pages, a longer whole-request deadline). No database lock is held during the parse.
3. **Apply under fence.** In one transaction the worker locks owner, document and the job *at exactly the fence revision and `running`*. A job that was reaped, retried or cancelled meets another revision and is skipped without any write (the stale result is discarded; the newer attempt owns the outcome). It re-checks everything from step 1 plus the quota and version cap. Then, in that same transaction, it records the result **as the synchronous extraction does** (a new `extracted` version, text and extraction replaced, review reset, `documents.extracted` audit) and moves the job to `succeeded` with the outcome (the extraction status) and the page count.
4. **PDF worker unavailable** (down, or reply invalid): nothing is recorded on the document. The job returns to `queued` with a backoff, or becomes `failed` (`worker_unavailable`) after three attempts. The owner sees `failed` and can retry.
5. **Restart or crash.** The claim is committed, and the result and the job state commit together, so a crash leaves either a running job whose lease expires or a finished job. The next pass reaps an expired running job. Because the document write and the job write are one transaction, an expired job has by construction no recorded result, so reconciliation is: requeue it, or fail it `lease_expired` after three attempts. A late result from the original worker is discarded by the fence. Queued jobs survive any restart because they are rows.

### Refusal and truncation

A document over 12 pages, or an unreadable, blank, malformed or copy-restricted one, ends with the PDF worker's status (`resource_limit`, `no_text`, `invalid`, `encrypted`) recorded as an unreviewed version, as the synchronous path records its own refusals. Nothing is truncated: over the cap the answer is `resource_limit` and no text is stored. A copy-restricted PDF is never opened further. A job is not refused up front for `encrypted`: the worker's own refusal is recorded, as in the synchronous path.

### Limits and budgets (provisional engineering ceilings, not decisions)

In `backend/app/upload_limits.py`, repeated in `pdf-worker/worker.py` (a test compares them): 12 pages for the background mode only (synchronous stays 2); one running job at a time; queue depth 10 jobs queued or running; three attempts per job; three owner retries; a lease of 180 seconds; a whole-request deadline of 120 seconds in the PDF worker for the background mode (the API waits 130 seconds). **These numbers are safety ceilings chosen so the candidate can run. None is derived from a measurement or the baseline, none is a performance target and none is the owner's final resource setting.** The owner said budgets are derived from candidate evidence: the evidence entry points below record setup and full-path timings so A1 can propose real budgets afterwards. The 1.5-second proposal is used nowhere.

### Frontend

In the document view of an owned PDF, only when the status route says `enabled`: a panel "Background OCR (candidate, up to 12 pages)" with the button "Run OCR in background (up to 12 pages)", the latest job (queued, running with attempt n of 3, succeeded with outcome and pages, failed with reason), a "Retry background OCR" button for a failed job and "Refresh status". The panel polls every 3 seconds while a job is queued or running. The existing "Run OCR (up to 2 pages)" button and wording are unchanged. The client's extraction parser (`parseExtraction`) accepts the optional key `mode` only as `background`, only on the OCR engine, and only then lets a result exceed two pages (to 12); an unmarked OCR result stays capped at two pages, and a `mode` on the text engine or with any other value is refused.

## Database change (awaits owner approval of this concrete form; applied nowhere)

**Migrations and database grants are the owner's decision.** The owner's record approves D2 (a dedicated restart-safe `ocr_jobs` migration at the next revision with bounded grants). The concrete migration and grant list below are my proposal under that approval, and item (b) is something the record does not mention. They await the owner's approval and must not be applied to a non-disposable database before it.

Migration `0056_background_ocr_jobs` (`down_revision = 0055_filing_opaque_original`; 0056 was the expected revision and is the next free one at this base):

(a) New table `public.ocr_jobs`: `id`, `document_id`, `owner_id`, `scope_key`, `source_revision`, `state`, `revision` (the fence), `attempts`, `retries`, `reason`, `outcome`, `result_revision`, `pages`, `created_at`, `updated_at`, `next_attempt_at`, `lease_expires_at`, `started_at`, `finished_at`. Check constraints for state, timing, the closed reason and outcome vocabularies, scope and ranges; a unique partial index allowing one queued or running job per document; an index for due work. It stores identifiers, counters and fixed codes only: no text, hash, path or file name. The old jobs table (`durable_jobs`) and the authorization outbox are not touched. A trigger function `butler_seal_ocr_job()` (row trigger before insert, update and delete, and a statement trigger before truncate): no delete or truncate ever; an insert must be a fresh `queued` job (revision 1, zero attempts and retries) for an active document of the same owner and scope at exactly `source_revision`; an update may change only the mutable columns, must raise `revision` by exactly one and may make only the transitions `queued→running`, `queued→cancelled`, `running→queued|succeeded|failed|cancelled`, `failed→queued` (a retry); attempts rise by one only on `queued→running` and are reset only by a retry; a terminal row moves only `failed→queued`.

(b) **Replaces `butler_pdf_extraction_valid(jsonb,text)` (migration 0025)** with the same body plus one optional extra key, `mode`. `mode` is valid only as the string `background` on the OCR engine, and only an OCR result carrying it may exceed two pages (the existing ceiling of 12 stays). An OCR result without it keeps the clause `OR (engine='poppler-tesseract-v1' AND pages>2)`, so the synchronous path and every legacy receipt stay at two pages in the database. Only `ocr_jobs.apply` sets the mark (`extraction_json` gets `"mode":"background"`); the synchronous path and upload never do. This is wider than the table the record names and **needs the owner's explicit confirmation**: it changes the validator, and the extraction record gains a key in the isolated candidate, in every environment that applies the migration. The application keeps the two-page ceiling for the synchronous path (`pdf_ingestion.validated` and the `OCR1` worker mode), and the background path is off unless gated. If the owner refuses (b), the candidate cannot store a result over two pages and the 12-page validation cannot be done. (An earlier form of this change dropped the clause for all OCR; the PostgreSQL run on `1033f03` showed that this let an unmarked three-page receipt through, so it was narrowed.)

Grants (`backend/app/runtime_role.py`, applied by role setup, not by the migration): `SELECT, INSERT` on `ocr_jobs` and `UPDATE` only on the mutable columns. No `DELETE`, no `TRUNCATE`, no other table; existing grants are unchanged.

Downgrade refuses, changing nothing, while any `ocr_jobs` row exists (rows are sealed and the application cannot remove them; history is not removed to bypass a guard) or any document or version holds background-marked OCR extraction metadata; otherwise it drops the triggers, function and table and restores the 0025 validator.

PostgreSQL tests that create `ocr_jobs` rows (which can never be deleted) run in the fresh-database `ws` fixture only.

## Security

- Default off, development and test environments only, owner only, same session, CSRF and scope authority as other document writes. The worker has no new network or file access: it reads the original from the database and talks to the PDF worker over its existing local socket.
- Fencing stops a stale or duplicate worker from writing; the re-checks at claim and apply stop a job from writing for an inactive, revoked, changed or forgotten source.
- The PDF worker's confinement is unchanged except two native details: the guard accepts `render1` to `render12` (it accepted `render1` and `render2`) and the worker accepts the `OCR2` prefix. These need review as native components (open question 4).
- Document text and bytes are never logged, echoed in a refusal or stored in a job. Denials carry fixed event names.
- No data leaves the private environment.

## Not in this slice

Activation, any change to the deployed family installation, real or family data, model changes, final resource settings, owner acceptance of the β, automatic OCR on upload, OCR above 12 pages, a heartbeat entry for the new worker (it needs a separate constraint change), a scheduler, partial results, owner cancel, an admin view.

## Evidence entry points (prepared; not run in the authoring environment)

- In-process tests (SQLite, a fake parser) and the PostgreSQL module `backend/tests/integration/test_ocr_jobs_postgres.py` (fresh `ws` database).
- Browser spec `frontend/e2e/ocr-background.spec.ts`, switched on in the `ocr_candidate` phase of `scripts/test-containers.sh`.
- `scripts/ocr-candidate-evidence.py`: full-path timing over HTTP against an isolated candidate stack (1, 2, 3, 12 and 13 pages, retry), with setup time reported separately from the job time.

## Clarifications

- Can the interface show a 12-page OCR result without the marker? No. Only a result carrying `mode: background` on the OCR engine may exceed two pages, in the database validator and in the client parser alike.
- How do the PostgreSQL tests move time? Through the application clock (`identity.now_utc`), never by rewriting a job row into the state it already holds, which the seal refuses.
- Does 12 pages change the synchronous path or the deployed stack? No (owner record D1).
- Why not `durable_jobs` or the outbox? Owner record D2; and `durable_jobs.approval_id` is required.
- Is an OCR over the cap truncated? No; the PDF worker answers `resource_limit` and no text is stored.
- What happens to a job whose document changed? It ends `cancelled` (`source_changed`), at claim or at apply.
- Is a result stored for a forgotten document? No; apply re-checks the state and cancels.
- Is a copy-restricted PDF refused up front? No, parity with the synchronous path: the worker's `encrypted` is recorded and nothing is extracted.

## Open questions (not answered by the owner)

1. Owner confirmation of the concrete migration, including (b) the validator change, and of the grant list.
2. Operational budgets (lease, deadline, queue depth, concurrency, attempts): A1 proposes them from candidate evidence; the values here are ceilings only.
3. Whether the Mini candidate stack may use `BUTLER_ENV=development` (this spec allows only development and test).
4. Review of the native guard and PDF worker change.
5. The final spec number (A8 `t_b85a42e8`).
6. Whether an up-front refusal of `encrypted` documents is preferred over parity with the synchronous path.
7. Whether the OCR worker should appear in the worker-status heartbeat (needs a constraint change, so a second migration decision).
