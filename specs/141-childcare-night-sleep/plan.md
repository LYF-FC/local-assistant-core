# Plan: spec 141

- `backend/app/care_types.py`: the optional `part`.
- `backend/app/care_proposals.py`: night, nap and waking words in French, English and Spanish, and the optional question.
- `backend/app/care_nights.py`: pure pairing, wakings and typical values, without a database.
- `backend/app/care_journal.py`, `care_routes.py`: the bounded read and its route.
- `frontend/src/care-nights.ts`, `CareNights.tsx`: strict parsing and the Today section.
- `frontend/src/care-summary.ts`: time awake is not sleep.

Stored entries are JSON snapshots per revision, so the new optional value needs no migration. To undo, revert the code. An older version refuses entries that carry `part`, so once such entries exist, keep the value in the types when reverting the rest.
