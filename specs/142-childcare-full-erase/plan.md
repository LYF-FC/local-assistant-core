# Plan: spec 142

- `backend/app/care_erasure.py`: the command (`init`, `erase`, `check`, `reconcile`) and the record.
- `backend/app/care_journal.py`: the export file is built by one function, used by the parents' download and by the erase. The file does not change.
- `infra/core/erasure-guard.override.yml`: a small service on the internal data network, on the table-owning connection. It checks anew for each question and answers yes or no. The API's account cannot read the audit trail, so it cannot run the whole check itself.
- `backend/app/erasure_gate.py`: the entrypoint of the API's container with that file. It asks the guard and becomes the API only after a yes. Being the entrypoint, it also runs when Docker starts the container without Compose.
- `docs/CHILDCARE_ERASE.md`: the operator's steps.

Rollback: stop using the guard file and revert the code. An erase itself cannot be undone except from a backup.
