# Plan: spec 134, slice A

1. `care_foods.py`: a pure calculation over meals and symptom days (R2 to R5).
2. `care_journal.foods` and `POST /api/v1/care/foods`: existing authority, live entries, journal timezone, audit (R1, R6, R7).
3. `CarePanel.tsx`: opened on demand, read again with the timeline; comma list in the correction form (R3, R8).

Built on spec 130. Rollback: revert the commit; no data changes.
