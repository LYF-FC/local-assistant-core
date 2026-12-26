# Proposed storage and access for the first γ slice

This is a design on the Spec 121 baseline. Review the migration and permission diff before activation. The first slice covers typed capture, proposal review, duplicate resolution and the daily timeline.

## Access and boundaries

Use the existing session and CSRF checks. On every journal request, require an active `parents_child` grant and membership in the specific journal. Check both again within the transaction that confirms a draft or saves a correction. Give neither a household grant nor technical-admin status implicit journal visibility. Apply the same gate to list, detail, summary, hints and revision history. Scope the lookup before resolving an event or returning a duplicate candidate. Keep counts and evidence out of generic search, memory, document answers and telemetry.

Reuse the session and audit mechanisms, with a dedicated journal store. Generic shared memory makes active records eligible for context, so it cannot be the authoritative store for these events. The first install uses an explicitly provisioned journal with two named accounts represented by their existing account IDs. Engineering fixtures use synthetic principals.

## Proposed records

| Record | Purpose |
|---|---|
| Journal and membership | Opaque journal and subject identity, parent IDs, and agreed IANA timezone for the day view. The normal application path reads memberships. Provisioning and revocation are separately authorized. |
| Confirmed event | Stable event ID, journal ID, type, occurrence time or explicit uncertainty, entry timestamp, actor and current revision. Typed values are validated per event type, preserve units and allow omissions. |
| Event revision | Append-only revision owned by the event, actor, timestamp, typed snapshot and provenance. A partial correction merges only fields the parent supplied. Retain prior values and contributions. |
| Confirmation receipt | Unique journal, parent and client submission key, with the confirmed event IDs and an integrity binding to the payload. Matching retries return the same result. A changed payload under the same key is rejected. |

Typed capture proposes a draft with event candidates and optional follow-ups. A model result is untrusted input. Validate the structure and show it to the parent; only the confirmation endpoint can create journal events. Keep draft text out of audit metadata. The first slice does not persist raw capture as part of the confirmed record. Audio and archive retention are addressed independently before those lanes activate.

## Confirmation, corrections and duplicates

Serialize confirmations within a journal for the first two-parent release. Inside the transaction, check current access, check the submission key, and recompute possible duplicates against committed events. A first submission cannot silently merge with a second. If a candidate now exists, return it to the authorized parent for an explicit same-or-different decision. Bind the decision to the candidate ID and current revision. If another parent changes that revision before save, show the current version and ask again. When a parent explicitly selects a different event, preserve both. Saving event revisions, confirmation receipt and minimal audit metadata is atomic.

Timeline queries group by occurrence time in the journal timezone. The last logged entry is based on confirmation time, so backdated entries appear in the right place on the timeline and can still be the latest activity. Keep date-only or uncertain times explicit rather than manufacturing a precise timestamp. Future import, voice and reminders use the same event identities and must preserve this boundary.

## Migration and validation

Propose a dedicated migration and explicit runtime table grants after the schema is reviewed. Runtime may read membership and may never grant itself journal access. Event mutations use bounded repository APIs. Revisions and receipts are append-only under the runtime role. Separate recovery tests cover rollback and non-reappearance of revoked access. Test with disposable PostgreSQL and two permitted parents plus household-only, technical-admin-only and revoked identities. Check cross-journal ID guessing, simultaneous capture, stale duplicate decisions, edited retries, and absence from existing search and answer routes.

### Exact schema proposal for independent review

Allocate the migration number at integration after the β migration order is
known. The first migration is schema-only. Operator provisioning creates one
journal and its membership rows separately from migration and ordinary app
traffic.

| Table | Integrity | Runtime access |
|---|---|---|
| `care_journals` | UUID primary key, opaque subject ID and validated IANA timezone. Journal settings are operator-managed. | SELECT |
| `care_journal_members` | Primary key `(journal_id, user_id)`. Both references are foreign keys. Revocation changes active state and records when access ended. | SELECT |
| `care_entries` | Primary key `(journal_id, entry_id)`. An enumerated type, occurrence precision, actor and confirmation time are required. The current revision points to that same entry, through a deferred composite foreign key. | SELECT, INSERT, UPDATE of the current revision pointer only |
| `care_entry_revisions` | Primary key `(journal_id, entry_id, revision)`. Foreign key to the entry, positive revision, author, revised timestamp and validated typed snapshot. The source is one of `typed_entry`, `typed_merge`, `typed_correction`, `typed_void`; a void revision carries `voided` and a `void_reason` in its snapshot and is the entry's last revision. | SELECT, INSERT |
| `care_confirmation_receipts` | Primary key `(journal_id, parent_id, submission_key)`, canonical payload digest and immutable ordered confirmed entry IDs. The transaction verifies that all referenced entries belong to this journal. | SELECT, INSERT |

Reserve the PostgreSQL two-integer advisory-lock namespace `1508311` for
care journal writes. Use the first four bytes of SHA-256 over the canonical
16-byte journal UUID as a signed big-endian second key. Hash collisions may
serialize unrelated journals and never grant access. Both runtime
confirmation and operator membership writers take this same exclusive
`pg_advisory_xact_lock` before reading authority or writing any row. Use
bounded local timeouts and require PostgreSQL READ COMMITTED, failing closed
if isolation or lock acquisition is unsuitable. Membership stays SELECT-only
for runtime. Check current access after locking in every confirmation, and
verify a previously revoked parent is denied despite an existing session.

Insert an entry head with its non-null pointer set to revision 1 and insert
revision 1 before commit using the deferred foreign key. On corrections,
append the next positive revision and move the pointer in the same locked
transaction. The pre-commit service invariant is that the pointer equals the
greatest revision. Revisions and receipts are append-only for runtime.
Serialize each validated, typed confirmation into deterministic canonical
UTF-8 JSON with sorted object keys, defined null/omission behavior and
canonical time and numeric forms before hashing. Preserve list order.
Receipt entry IDs must be verified against the journal inside the locked
transaction.

Downgrade may drop only the five `care_*` tables and any types owned by
this migration, tables first. Refuse when any of the five tables contains
rows. Spec 121 is a feature identifier and reserves no Alembic number. The
number is allocated at integration on the current predecessor.

A5 should execute empty and populated downgrades, invalid timezone
provisioning, cross-journal rejection including receipt entry IDs, pointer
and positive-revision invariants, simultaneous confirmations, changed
same-key payload changes, revocation-first ordering, duplicate revision
conflicts and search/citation isolation using disposable PostgreSQL. Verify
runtime cannot row-lock or change membership, delete journal records or
rewrite revisions/receipts. Exercise non-READ-COMMITTED rejection and lock
timeouts. Rehearse restoring isolated data without reintroducing a parent's
revoked access by reconciling with current identity authority.
