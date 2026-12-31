# Spec 142: full erase of a childcare journal, and the guard against older backups

**Status:** branch engineering, synthetic evidence only. Awaiting the owner's decision. Nothing was run on the family installation.
**Answers:** open question Q5 of spec 121 for the full erase (steps S2 and S3). Erasing a single entry stays impossible.

## Goal

The operator can erase one whole journal for good, and restoring an older backup cannot quietly bring it back.

## Rules

- **R1** The erase is an operator command on the table-owning connection. No route, button or background job uses it. The application's own role gains no right and still cannot delete anything.
- **R2** It asks for the journal's complete export, as a file, and compares it with the journal under the journal's lock. An older or shortened file is refused and nothing is erased.
- **R3** It asks for the journal's id twice.
- **R4** It deletes every row of the journal in the eight childcare tables, in one transaction, and checks that none is left. A childcare table it does not know refuses the erase.
- **R5** Other journals, accounts, permissions and all other data stay.
- **R6** A parent who is signed in is refused from then on. A save that was waiting is refused and leaves nothing.
- **R7** The audit trail keeps the journal's id and the number of rows, no content. Older audit rows, which hold ids and counts, stay.
- **R8** Afterwards the tables are rewritten, so that the deleted rows leave the database files.

## The guard

- **R9** Erased journals are listed in one file outside the database and outside its backups: id and time only, nothing about a child.
- **R10** The file is on the disk before the erase is committed, also on a second attempt and on `reconcile`: a line left by an attempt that failed is written again and waited for. If the erase then fails, the check reports the journal and the same command finishes the work.
- **R11** With the guard file added to the stack, Butler's API does not start while an erased journal is in the database, or while the record is missing, damaged, or older than an erase, first or repeated, that the database knows of. `erase` and `reconcile` refuse such an old record too.
- **R11b** The check runs anew each time the API's container starts, also when Docker starts it again by itself after a crash or a restart of the computer. It uses the API's own restricted database role: no privileged password, new right, service or network.
- **R11c** After a refusal the running container does not check again and stays closed. This is not a lock: a new start of the container, by the operator or by Docker, checks again and opens the API when the reason has gone. A restored database needs more steps than this one before anyone may sign in, so the operator **must stop the API before any repair**, `reconcile` included, and start it only after the last recovery step. A stopped container also stays stopped when Docker restarts. The refusal, `reconcile` and the guide say so. Only an unreachable database is asked again by itself.
- **R11d** The restricted role cannot read the audit trail. Each erase therefore also leaves the ids of all erased journals in the database, as a comment on the primary key of `care_journals`, in the same transaction. Every role can read it, only the table's owner can change it, and a dump carries it. The operator's `check` compares it with the audit trail, and `reconcile` writes it again.
- **R12** `reconcile` erases again what an older backup brought back, without asking for the export.

## Limits

- Backups made before the erase still hold the journal until they are deleted. The nightly job keeps the newest copies on the Mac and never deletes on the NAS: the owner deletes the older ones there.
- The exported file is the owner's to keep or delete.
- The record is not signed. If it is replaced by an old copy together with an older database, the guard cannot know. That is why it needs a second, current copy.
- The PostgreSQL write-ahead log and the disk may hold traces for some time.
- The guard protects a stack started with its file. Starting without that file skips it.
- The API's container can read the record: ids and times. A restore that leaves comments out hides an old record from the API's own check until the operator's `check`, which is a step after every restore.
- The guard decides when the API starts. Restoring a database under a running API is not noticed until its next start: stop Butler first.
- "On the disk" is what the system reports to the container; a disk's own cache is not covered.

**No migration, grant, role, model or outbound access.**
