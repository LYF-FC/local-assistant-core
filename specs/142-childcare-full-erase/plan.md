# Plan: spec 142

- `backend/app/care_erasure.py`: the command (`init`, `erase`, `check`, `reconcile`) and the record.
- `backend/app/care_journal.py`: the export file is built by one function, used by the parents' download and by the erase. The file does not change.
- `infra/core/erasure-guard.override.yml`: a check that must succeed before the API starts.
- `docs/CHILDCARE_ERASE.md`: the operator's steps.

Rollback: stop using the guard file and revert the code. An erase itself cannot be undone except from a backup.
