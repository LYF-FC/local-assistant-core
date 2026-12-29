# Plan: spec 138

1. `care_types.Vaccine` gains optional values; `future_problem` allows a planned vaccine; `correct` checks the day again (R4, R7).
2. `care_journal.vaccines` and `POST /api/v1/care/vaccines` (R1); `last_happened` leaves planned ones out (R5).
3. `CareVaccines.tsx` and `care-vaccines.ts`: lists, and a form that adds one item to the review (R2, R3, R6).

Built on spec 135. Rollback: entries with the new values would be refused by older code on correction, and stay readable.
