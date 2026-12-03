# A5 independent validation contract

A5 designed the cases below from the requested user outcome and Specs 069/078, before implementation. This is a freeze of the evidence required, not a result or authorization for real data.

| Case | Expected observation |
| --- | --- |
| Browser-to-Finder | Replay produces one document. Review keeps Unknown. Plan approval alone writes nothing. A separate exact request produces one openable PDF whose SHA-256 and size match the approved original. Repeating the request leaves one execution and one file. |
| Existing file, including identical bytes | Existing bytes and file identity stay unchanged. Identical bytes without exact ownership evidence cannot establish successful filing. No overwrite, suffix rename or automatic adoption. |
| Destination boundary | Reject unsafe, aliased or substituted roots and paths, symlink components, missing or read-only mounts, denied access and exhausted space. Preserve sentinels. An indeterminate destination remains unknown; there is no fallback root. |
| Authority and audit | A peer, revoked or inactive owner, stale source/plan and cancelled or forgotten request cannot publish. Verify claim/audit committed before effect, current permission at publication and no sensitive path or original bytes in diagnostics. |
| Competing and late workers | Two workers for one request and two requests for the same physical path produce at most one file. Suspend a worker and verify a stale claimant cannot publish after reconciliation or update the newer sealed history. |
| Process interruption | Kill separately before claim, after claim, during staging, after staging and after exclusive publication before the database outcome. The final name never contains partial bytes. Reconcile from trustworthy evidence or hold unknown. No blind retry. |
| Older DB and newer folder | Restore with consumers quarantined. Match exact evidence where available, hold missing/conflicting evidence, and never write again on ambiguous recovery. A newly issued request cannot adopt a copy from a lost execution identity. Restore cannot revive forgotten or revoked intent. |
| Export change or forget | Deletion, tampering or loss after filing cannot trigger replay. Distinguish a historical receipt from a currently matching copy. An already exported copy remains after forget, with the limitation visible to the owner. |

Record exact source and image IDs and the mount used. Use disposable PostgreSQL, separately started worker processes, controlled kill barriers and before/after hashes and file counts. Inspect request revisions and audit/history alongside results. Exercise the actual Mac bind mount. SIGKILL is process-level evidence and cannot substitute for host power-loss evidence.

## Pre-implementation design gates

- Confirm the exact dedicated folder and mount identity, with workers quarantined on restore. Proposed host path: `~/.local/share/Butler/invoice-filing-pilot`. Do not mount a home or Documents directory as the root.
- Settle a durable purpose-bound authorization and the route for retrieval of the approved original version. A synthetic request must not become authority for a disk copy.
- Serialize lookup and publication on the recognized root. Revalidate the exact DB claim and the source/version under the established locks at publication. Verify no late effect after revocation or a newer claim. A stale DB result fence alone is insufficient.
- Define proof of ownership and outcomes at each crash boundary. No xattr dependency on the observed Mac Docker bind mount. Check a same-inode staged-link proof with a fresh process, and specify how evidence and temporary files are retained or reconciled before choosing this mechanism. Without a safe proof or a trustworthy absence, hold unknown.
- State timeout and retry rules, restore quarantine, and wording before implementation.
