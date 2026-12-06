# Synthetic paper-invoice restart evidence

Scope: one fresh, disposable Spec 078 rehearsal on the Mac, synthetic PDF invoices only. The journey, commands and limits are in [MVP-01 owner rehearsal](./MVP01_OWNER_REHEARSAL.md), section "Third journey: the paper invoice (spec 078)".

This page is a recording checklist. It is **not** acceptance, not a test result, not a real integration and not production. Record what you observe. Do not infer a pass.

## Evidence labels

- **Metadata only**: the synthetic filing ledger stores the PDF's SHA-256, size and logical path. It never stores PDF bytes, invoice values or review content. The PDF bytes stay in the application database.
- **Container restart** (`restart`): restarts the api, web, caddy, reminder_worker, filing_worker, synthetic_answer_model and pdf_worker containers. **PostgreSQL is not in this list and must stay up.** This is not a host reboot.
- **SIGKILL** (`restart --kill`): SIGKILL of the container main processes of api, reminder_worker, filing_worker, synthetic_answer_model and pdf_worker, then started again. **PostgreSQL is not killed.** caddy and web are not killed. This is not a host reboot.
- **Not exercised**: host reboot, Docker Desktop restart, clean-host recovery, a restart while a filing is Pending, the offline PDF worker step (`pdf-worker stop`, `invoice-pdf-offline.eml`) and its version-quota behaviour, verified PDF reader confinement, OCR accuracy.

## 1. Record base, head and environment

- [ ] Base revision (commit or checkout identifier) at the start.
- [ ] Head revision: the revision of the last `rebuild`. Source edits count only after `rebuild`.
- [ ] Uncommitted changes at start and at each `rebuild` (`git status --short` summary).
- [ ] macOS version, Docker Desktop version, `docker compose version`.
- [ ] Compose project `local-assistant-core-mvp01-owner`; database `butler_test_mvp01_owner`.
- [ ] Fixture SHA-256 values, checked by `start`/`rebuild`:
  - `invoice-pdf.eml`: `1a9da9a9540a78f1772af19550b5c92038e14c03b7077e0b6eb9fd298e416680`
  - `invoice-scan.eml`: `8847cd9921927af49514285bef440bf0e65b333d3c08088376422a171f3a15af`
- [ ] Mac kept awake for the whole run.
- [ ] Sign-in budget: at most 3 on this stack (limit 5 per account per 15 minutes; never cleared). Previous sign-in attempts on this stack, including failed ones, count toward this limit. Log each sign-in: used __ / 3.
- [ ] PostgreSQL baseline: `docker compose -p local-assistant-core-mvp01-owner ps -q postgres`, then `docker inspect --format '{{.Id}} {{.State.StartedAt}}' <id>`. Record: ____.

## 2. Fresh disposable start

- [ ] `bash scripts/mvp01-owner.sh start`, then `bash scripts/mvp01-owner.sh rebuild`.
- [ ] If startup reports an existing stack, a fixed subnet or a port conflict: stop and record it. Leave other stacks and their data intact.
- [ ] `bash scripts/mvp01-owner.sh status` shows `pdf worker : running`.
- [ ] Compare the CA fingerprint printed by the script with the one you imported. Do not bypass a warning.

## 3. Baseline (before any restart)

- [ ] Sign in once. Log it.
- [ ] Ledger baseline from `status`: `effects: ____`.
- [ ] Import `invoice-pdf.eml`, then import it again (expect "Exact email already imported"). Import `invoice-scan.eml`.
- [ ] Extraction badges: `invoice-pdf` = Text extracted; `invoice-scan` = No text found, then OCR run. Record the OCR warning and the observed text. Make no claim about OCR accuracy.
- [ ] Review and plan, one row per document:

| Document | Document ID | Revision | Source SHA-256 | Extraction state | Review | Plan revision | Filing ID | Filing state |
|---|---|---|---|---|---|---|---|---|
| `MVP01-2026-003` (text PDF) | | | | | | | | |
| `MVP01-2026-004` (scan) | | | | | | | | |

- [ ] Scan: compare the extracted text with the original (**View original pages**). Do not confirm a misread value. Confirm only the fields you have verified in the original. Leave the Total **Unknown**. Record any invoice number or other field you cannot verify in the original as **Unknown**. If a destination is required and no plan can be suggested, use the supported manual destination described in the linked rehearsal guide.
- [ ] Plan: approve **the plan only**. Nothing is filed yet.
- [ ] Request filing with both acknowledgements. Confirm Pending → Filed.
- [ ] Filing history per filing: `requested` → `attempted` → `filed`. Record the filing ID and history exactly as shown.
- [ ] Ledger after filing: `effects: ____`. Expected: +2 in total if both documents are filed (+1 per filed document).

## 4. Restart 1: container restart (`restart`)

- [ ] `bash scripts/mvp01-owner.sh restart`. The printed line must say CONTAINER RESTART, PostgreSQL stays up, not a host reboot.
- [ ] PostgreSQL container ID and `StartedAt` equal the baseline from section 1. Record: ____.
- [ ] Sign in only if asked. Log it.
- [ ] Per document, compare with the baseline table: same document ID, title, revision, source SHA-256, extraction state, review state and plan revision.
- [ ] Per document: exactly one filing, same filing ID, state Filed. History is still exactly `requested` → `attempted` → `filed`.
- [ ] `status`: ledger `effects: ____` equals the post-filing baseline.
- [ ] `status` lists the containers as running and healthy.

## 5. Restart 2: SIGKILL (`restart --kill`)

- [ ] `bash scripts/mvp01-owner.sh restart --kill`. The printed line must name SIGKILL of api, reminder_worker, filing_worker, synthetic_answer_model and pdf_worker, followed by "then recreate/start". The line says nothing about PostgreSQL. PostgreSQL continuity is checked only by the ID and `StartedAt` comparison below.
- [ ] PostgreSQL container ID and `StartedAt` still equal the baseline. Record: ____.
- [ ] Sign in only if asked. Log it.
- [ ] Repeat every check in section 4 on the same document and filing IDs.
- [ ] Any new filing or new history entry is a discrepancy (section 7).

**Ledger evidence comes only from `status` observations in sections 3–5.** `scripts/mvp01-owner-check.py paper-verify` is not ledger evidence. Its check asserts only that the count is unchanged across the restart. It does not test the +2 total against the baseline, and it is skipped when the counts are not passed.

**Do not run `paper-verify` against this stack.** It signs in through an origin passed as a parameter, and nothing stops it from using the owner origin or account. Its sign-ins would not appear in this checklist's budget. If you run it at all, run it only on a disposable copy, record each sign-in on a separate line of the run summary, and treat its output as separate agent evidence that does not replace the observations above.

## 6. Extraction review plan and request history

For each document, after each restart:

- [ ] Extraction state and the section text that says what was read.
- [ ] Review: attestation time, confirmed fields, fields left Unknown (Total must remain Unknown for the scan).
- [ ] Plan revision, and whether it changed.
- [ ] Filing request history (sequence and displayed times) with the filing ID.
- [ ] Number of filing requests per document is unchanged from the baseline.

## 7. When to stop and record a discrepancy

Stop. Write a discrepancy entry (command, time, expected, observed, `status` output). Do not silently continue if any of these happen:

- [ ] Document ID, title, revision or source SHA-256 changes across a restart.
- [ ] Extraction state or review state changes without a user action.
- [ ] A filing is not Filed, shows `unknown`, or there is more than one filing for a document.
- [ ] Filing history differs from `requested` → `attempted` → `filed`.
- [ ] Ledger `effects` changes across a restart, up or down.
- [ ] `restart` or `restart --kill` does not bring services back (wait timeout, unhealthy service in `status`).
- [ ] The PostgreSQL container ID or `StartedAt` changes, or PostgreSQL is reported down during a restart.
- [ ] Sign-in is refused by the rate limit, TLS fails, or the CA fingerprint does not match.
- [ ] The PDF worker shows STOPPED without you having stopped it.
- [ ] Ledger or filing output exposes PDF bytes or invoice values (metadata-only boundary).
- [ ] `start` refuses because of a subnet conflict.

After recording, decide whether to continue or start a fresh rehearsal. A discrepancy is not a pass.

## 8. Limits to keep in the write-up

- Synthetic PDF bytes only, read by the real Poppler (text) and Tesseract (OCR) on this Mac.
- OCR accuracy is not claimed. One scan on one setup was observed.
- PDF reader confinement: default Docker seccomp profile plus an in-process guard. Not verified confinement for this stack.
- Filing is metadata-only: hash, size and logical path. No PDF bytes in the ledger.
- Restart evidence is container restart and SIGKILL of the application and workers, with PostgreSQL up. No host reboot and no clean-host recovery.
- **In-flight filing not exercised.** The baseline completes each filing before any restart, so a restart during a Pending filing (where duplicate filing is most likely) is not tested here.
- **Offline PDF worker not covered.** The `pdf-worker stop` step, `invoice-pdf-offline.eml`, and its version-quota warning are outside this checklist. Do not describe them as covered.
- One restart of each kind per run. No repeated restart cycles.

## Run summary (fill in)

- Base revision:
- Head revision (last `rebuild`):
- Uncommitted changes:
- Environment (macOS / Docker Desktop / compose version):
- PostgreSQL container ID and `StartedAt` (baseline / after `restart` / after `restart --kill`):
- Documents and filing IDs:
- Ledger `effects`: baseline ____ → after filing ____ → after `restart` ____ → after `restart --kill` ____
- Sign-ins used on this stack: ____ / 3
- Other sign-ins (scripts, disposable copies): ____
- Discrepancies: none / see entry ____
- Result: observations recorded. Not acceptance.
