# Plan — synthetic invoice local-folder pilot

1. A5 freezes the positive, negative, crash and restore matrix before implementation. A1 confirms the exact unsynced root and the implementation shape below. A3 captures the feature contract, tasks and data/authority impact before changes.
2. Use a disposable named project, an exact test root and an installation marker. The worker must prove it has the intended mount rather than an empty fallback directory. Verify descriptor-relative access, no replacement, same-volume publication and file/directory durability behavior on the Mac mini's actual Docker bind mount before claiming those properties.
3. Map each exact request to the destination and current source. Existing spec 069 rows are synthetic authority only. If durable destination binding requires schema changes, specify the compatibility and rollback path, including an upgrade test proving existing rows cannot write files. Do not waive this condition to avoid a migration.
4. Settle the durable identity/reconciliation design before coding. It must distinguish an owned publication from a byte-identical foreign file and tolerate process death between evidence writes and PDF publication. If the mount does not support a sound proof or safe absence, hold the outcome as unknown. Do not add a fallback writer, auto-import, overwrite or manual-delete path.
5. Keep real records and outbound inference outside the pilot. Review auth, privacy, audit, crash ordering and filesystem semantics independently. Verify on disposable PostgreSQL and on the target Mac, then prepare the owner walkthrough.

## Mac mini feasibility evidence

A non-root worker (UID 10001) in an offline disposable container opened a 0700 host bind mount using a no-follow directory descriptor. It staged a synthetic byte string, fsynced the staged file, published exclusively by hard link, fsynced the directory, and received FileExistsError on a second publication. A second open of the root lock respected a held flock in the probe. Setting a Linux user xattr returned EOPNOTSUPP on this mount, so the pilot cannot depend on xattrs. These observations constrain the next design choice. They do not prove crash persistence or constitute an invoice export.

See the [independent acceptance matrix](validation.md).
