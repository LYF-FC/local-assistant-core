# Plan — parent-only journal export (Spec 121 S1)

Read with [spec.md](spec.md). The smallest design that satisfies R1–R6; it reuses the existing gate, views and audit helper.

## Design

1. **Service** (`backend/app/care_journal.py`): `export_journal(db, token, csrf, body)` and `export_bytes(document)`.
   - `authority(db, token, csrf, journal_id, write=True)` — same session, CSRF, scope and membership checks as the other routes, plus the per-journal advisory lock and the second membership check, so a revocation committed first wins.
   - Three SELECTs on the journal (entry heads, all revisions, receipts), one name lookup, assembled into one dict with fixed ordering. No timestamp of the export, no payload digest.
   - One `audit` call with counts and the SHA-256 of `export_bytes(document)`; the session `last_seen_at` moves like on the other reads.
   - `export_bytes` = `care_types.canonical_json` + `\n`, used for both the digest and the response so they cannot differ.
2. **Route** (`backend/app/care_routes.py`): `POST /export` wraps the service in `run(..., unsafe=True)` (commit before release), returns a `Response` with the attachment headers on 200 and the usual JSON refusal otherwise.
3. **Client** (`frontend/src/care-api.ts`): `exportJournal` posts with the CSRF token, keeps the bytes as a `Blob`, validates format, version and journal id, and builds the file name from the journal id. Any non-200 becomes the existing generic `CareError`.
4. **Screen** (`frontend/src/CarePanel.tsx`): one "Export journal" button below the review block; it uses the existing busy/error/status handling and an object URL that is revoked after use.
5. **Registers**: route inventory entry and matrix wording in `backend/tests/`.
6. **Browser**: a new case in the already enabled `frontend/e2e/care-journal.spec.ts` (the fresh-stack phase of `scripts/test-containers.sh` runs the whole file, so no script change is needed) and two extra checks in `scripts/care-browser-fixtures.py check` (export audited; the unsaved-draft marker absent from the audit trail).

## Alternatives not taken

- A `GET` download link: the CSRF and exact-Origin rules of every care route are for POST; a GET would need a new rule.
- Reading under the plain read gate (no lock): simpler, but the export is the one action that releases everything, so it takes the same lock a confirmation takes. The cost is one short lock per export.
- A timestamp or a generated file name in the file: would break byte-identical output.
- Streaming or paging: not needed at this size (open question 5).

## Tests

| Level | What | Where |
|---|---|---|
| SQLite, real app and login | refusal matrix (household, administrator, scope without membership, other journal, unknown journal, no session, no/wrong CSRF, foreign Origin), revoked member with a live session, scope removal, content equal to timeline and history and receipts, no draft text and no payload digest, determinism across parents and time, headers, audit row content, audit failure releases nothing, no row changed, body strictness | `backend/tests/test_care_export.py` |
| PostgreSQL (disposable) | determinism and audit digest in the real database, runtime role still cannot DELETE, strangers refused, a revocation committed first beats a waiting export | `backend/tests/integration/test_care_export_postgres.py` |
| Frontend unit | request shape, exact bytes, file name from the id, refusal and format checks | `frontend/src/care-api.test.ts` |
| Browser (fresh stack) | download on a phone viewport, no unsaved text, same bytes as a second request, strangers refused | `frontend/e2e/care-journal.spec.ts` |

## Risks and boundaries

- A downloaded file is outside the application's control (open question 4).
- The lock makes an export wait behind a slow confirmation for at most the 2 s lock timeout, then 503 like any other care write.
- No migration, grant, delete or operator change.
