# Plan: spec 142

- `backend/app/care_erasure.py`: the command (`init`, `erase`, `check`, `reconcile`) and the record.
- `backend/app/care_journal.py`: the export file is built by one function, used by the parents' download and by the erase. The file does not change.
- `backend/app/erasure_gate.py`: the entrypoint of the API's container with the guard file. It runs the check and becomes the API only when it is clean. Being the entrypoint, it also runs when Docker starts the container without Compose.
- `infra/core/erasure-guard.override.yml`: that entrypoint and the record's folder, read-only. Nothing else.

Considered and not used: a service holding the owner's password (too much access for a long-running process), and a new role or a right to read the audit trail (needs a grant, for a list of ids that a comment can carry).

- `docs/CHILDCARE_ERASE.md`: the operator's steps.

Rollback: stop using the guard file and revert the code. An erase itself cannot be undone except from a backup.
