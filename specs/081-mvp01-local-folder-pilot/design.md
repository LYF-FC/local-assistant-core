# Design — crash-safe local-folder filing (spec 081)

Status: design written by A3, answering the gates in `validation.md`; revised after the A1 review and A5 diagnostic of
the first patch (publication marker, proof at the exact name, unreadable proof, bind mounts). Not a verification or
acceptance. Synthetic data only. A1's `spec.md`, `plan.md` and `validation.md` are unchanged.

## 1. Decisions

| Gate | Decision |
|---|---|
| Destination and root identity | A new destination kind `local_folder`, stored on the request together with `folder_root_id`, the installation id the API is configured with. The root directory holds a marker file `.butler-filing-pilot-root-v1` (JSON: schema, `root_id`, purpose). The worker publishes only if the marker's `root_id` equals both the request's `folder_root_id` and its own configured id. An empty mount point (a Docker fallback directory) has no marker, so it is `unavailable`, never written. The API never mounts or touches the folder. |
| Existing synthetic rows cannot write files | `destination` and `folder_root_id` are sealed by the existing filing trigger (immutable after insert). A check constraint forces `synthetic` rows to carry no folder fields and `local_folder` rows to carry a root id. The folder worker selects `destination='local_folder'` only, and the synthetic worker now selects `destination='synthetic'` only, so a folder row is never "filed" by the simulated destination. Approval of a plan stays non-executable; a folder request needs its own acknowledgement (`acknowledge_local_folder`) naming the destination kind. A restored older row keeps its own kind. |
| Exact bytes | The worker reads `document_versions.original_bytes` for the exact source revision under the same shared source lock as the claim, and requires: PDF header, size at most 128 KiB, SHA-256 equal to the record, and SHA-256 in the configured allowlist of published synthetic fixture PDFs (fail closed when the allowlist is empty). The same allowlist is checked at request time. |
| Serialisation of the effect against claim and revocation | Lock order stays owner, source (shared), review (shared), filing row. The disk effect runs **inside the database transaction that holds those locks**, after re-running the same authority inspection at the row revision the claim produced (`WHERE revision = fence ... FOR UPDATE`). Forgetting, cancelling or revoking takes the owner or source row exclusively and therefore waits for the effect; once it commits, a worker that starts later sees the change and writes nothing. A stale claimant (reaped, reconciled, re-claimed) fails the fence before any disk effect. The disk side is serialised by an exclusive `flock` on a lock file in the root, taken **after** the database locks (order: database, then flock) with a 5 second bound. |
| Pre-effect durable intent | The claim transaction (committed before any disk effect, as today) also stores `folder_proof`: 64 hex characters from `secrets`, set exactly once with the first claim and sealed by the trigger. |
| Exclusive publication | Bytes are written to a scratch file `.evidence/<proof>.staging-<random>`, fsynced, read back and renamed to `.evidence/<proof>`, so a partial copy never carries the proof name. Then the publication marker `.evidence/<proof>.publishing` (empty, exclusive) is created and it and the directory are fsynced. Only after that is the destination name created by `link(2)` (descriptor-relative, no symlink following) from the evidence file; `EEXIST` is a collision, never a replace. The directory is fsynced and the proof at the approved name is re-checked before success is reported. |
| Durable proof across the PDF/database window | Evidence and marker are never removed. A publication is proven only when the **exact approved pathname** (reached without symlinks) is a regular file with the same `st_dev/st_ino` as the intact evidence and holds exactly the approved bytes. Link count alone proves nothing. Once the marker exists, nothing is ever written again automatically. Extended attributes are not used (they fail on the observed Mac bind mount). Identical bytes with another inode are foreign and never adopted. |
| Fresh-process recovery | A new process answers a lookup from the proofs and the approved name alone (table in section 3). Only confirmed absence (`ENOENT`) of a proof counts toward a retry; unreadable, malformed or unsafe proof holds the filing unknown and is left in place. |
| Restore of an older database | A restored request must not regain write authority, with or without newer evidence in the folder: section 5a. In addition the worker quarantines writes while the folder holds proof names the database does not know (a backstop that no activation releases). A restored in-flight intent is matched to its exact evidence and recorded as filed without a second write. |
| Forget and export | Forgetting scrubs records and cannot recall the copy; proofs and the published PDF stay. Filed means "Butler proved its copy at the approved name and recorded it", not "a matching file exists now". Deleting or editing the copy after it was recorded never triggers replay (the request is terminal). |

## 2. Outcomes of the destination

`put` (publication) returns one of: `accepted` (published, or already ours), `collision` (name taken by a file that
is not ours), `transient` (failure that provably happened before the link: lock busy, no space, permission, read-only
or missing mount), `timeout` (anything uncertain at or after the link attempt: becomes `unknown` and is reconciled).

`lookup` returns: `filed`, `absent`, `unavailable`, `collision` (the name belongs to someone else and we never
linked), `unproven` (published bytes exist but ownership cannot be proven; the filing stays `unknown`).

## 3. Lookup decision table (flock held, root recognised)

"Good" evidence: readable regular file with the approved size and SHA-256. "Good" name: the approved pathname is that
same inode with those bytes. "Bad": anything unreadable, malformed (wrong size or bytes, non-empty marker) or unsafe
(symlink, directory, special file, symlinked path component).

| Marker | Evidence | Approved name | Result |
|---|---|---|---|
| bad | any | any | `unproven` (held unknown) |
| any | bad | any | `unproven` |
| present | good | good | `filed` |
| present | good | missing, foreign or bad | `unproven`: moved, deleted, replaced or never linked; held, never recreated |
| present | missing | any | `unproven` |
| missing | missing | missing | `absent` |
| missing | missing | present | `unproven` |
| missing | good, link count 1 | missing | `absent` (staged only; non-publication proven) |
| missing | good, link count 1 | foreign | `collision` |
| missing | good, link count 1 | bad | `unproven` |
| missing | good, link count not 1 | any | `unproven` (linked without a marker: not by this software) |
| root marker missing, id different or root or evidence directory unavailable | | | `unavailable` |

Publication uses the same table before writing: with a marker present it only reports `accepted` (table says `filed`)
or `timeout`; bad evidence is `timeout`; a foreign entry at the approved name without a marker is `collision`.

## 4. Crash matrix (what A5's kill points must observe)

| Death point | Disk | Database | Fresh process |
|---|---|---|---|
| before claim | nothing | pending | normal claim |
| after claim, before publish transaction | nothing | in flight | reaped to `unknown`; lookup `absent`; one bounded retry |
| during staging | partial scratch file only | in flight | `absent`; retry writes a new scratch file, the old one stays |
| after staging, before marker | complete evidence, link count 1, no marker | in flight | `absent`; retry reuses evidence and proof |
| after marker, before link (`after_intent`) | evidence and marker, no export | in flight | `unproven`: held unknown, never retried (deliberately conservative) |
| after link, before outcome | marker; evidence and approved name share an inode | in flight, transaction rolled back | `filed` by proof, no second write |
| after link, then export moved, deleted or replaced before reconciliation | marker; approved name not ours | in flight or unknown | `unproven`: held, nothing recreated, foreign file untouched |
| after outcome committed | as linked | filed | terminal |

Disk effect and database commit are two stores: SIGKILL evidence is process-level and does not prove power-loss
durability. fsync was exercised on the Mac bind mount but a host power loss was not.

## 4a. Why not alternatives

Sidecar files and file names are forgeable by anyone who can write the folder and say nothing about the inode.
Extended attributes are unsupported on the mount. A DB-only state would report Filed with the publication uncertain.
A random temp name per attempt would lose the proof if the intent were not stored first, hence the token committed
with the claim.

## 5. Timeouts, retries, restore wording

Flock wait 5 s; staging, read-back and link are local calls. Failures proven to precede the publication marker use the
existing backoff and the three-attempt limit (`attempts_exhausted`). Any failure at or after the marker is `unknown`.
In-flight reaping uses the existing deadline. Unknown reasons shown to the owner: `ambiguous_outcome` (publication
uncertain), `ownership_unproven` (Butler cannot prove its copy is at the approved name). `authority_expired`: the request outlived its write authority (section 5a). The restore procedure is in
`docs/LOCAL_FOLDER_PILOT.md`. Both Compose binds use `create_host_path: false`: a missing host directory is refused.

## 5a. Write authority across restores (migration 0040)

The gap: an older backup holds a pending request that was later cancelled, forgotten or revoked; the folder holds
nothing newer. Two database states alone cannot show which is current.

| Part | Rule |
|---|---|
| Database side | `filing_folder_authority`, append-only (activations and revocations). A row is current only if it is the latest, is an activation, and its cluster system identifier, database oid, filing-table oid and `xmin` equal what it recorded when inserted. `butler_folder_epoch()` is the single decision. A logical restore re-inserts rows and re-creates objects, so a restored activation is not current. The insert guard rejects mismatching values and never rewrites them. |
| Folder side | `.butler-filing-write-authority-v1` in the pilot root: root id and the epoch. Outside every database backup. Missing, unreadable, malformed, unsafe or different: no write. |
| Release | Explicit local command with database-owner credentials, exact database name, an active technical admin as audit reference and a decision literal; immutable audit; the folder file is written before the commit, so nothing is released unless both agree. The application role can only read. `revoke` removes the folder file first. |
| Binding | `folder_epoch` is set when the owner's request is accepted (refused without a current activation), sealed, and never exposed by the API. A later activation is a new epoch and never covers an older request. Rows from before 0040 have none. Database triggers refuse an insert or a new attempt without the current epoch. |
| Enforcement | A pass writes only if the database epoch is current and the folder holds the same one. Claim and publication re-check the row under a shared advisory lock held through the effect, which activation and revocation take exclusively; the adapter checks the folder epoch under the root lock before staging, marker or link. |
| Stale rows | Pending: left untouched while nothing is released; cancelled `authority_expired` once the worker may write again. Unknown: exact proof still records Filed read-only; proven non-publication cancels instead of retrying; anything unproven stays held. A new filing needs a new plan approval and request. |

Rejected alternatives: unknown-proof inventory (blind to this case); an epoch in configuration only (a raw
`pg_restore` would keep matching it); a restore runbook or wrapper script only (not enforced when bypassed).

Boundary: this fences **logical** restores of the whole database, whether or not anyone follows a procedure. A
physical rollback preserves every recorded identity. It is caught only if the folder epoch moved since the snapshot
(any activation or revocation); otherwise, or if the folder is rolled back too, it cannot be detected. `revoke`
before such a restore is the supported precaution. No claim of transparent rollback detection is made.

## 6. Limits stated up front

Process kill evidence only; no power-loss claim. One Docker Desktop bind mount observed. A death between the marker and
the link, or a link error after the marker, leaves a filing unknown for good although nothing was published: there is
no in-product release. A person with write access to the folder can forge or remove proofs (outside the threat model
of a single-owner pilot; removing both evidence and marker while the export is also gone reads as never published).
Case-folding and Unicode handling follow `destination-v1` (lower-case NFC). A restore still
brings back documents, plans and sign-ins forgotten or revoked after the backup; section 5a only stops restored
filing requests from writing. Partial or data-only restores that bypass guards are outside it.
