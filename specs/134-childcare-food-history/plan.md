# Plan: spec 134

## Slice A

1. `care_foods.py`: a pure calculation over meals and symptom days (R2 to R5).
2. `care_journal.foods` and `POST /api/v1/care/foods`: existing authority, live entries, journal timezone, audit (R1, R6, R7).
3. `CarePanel.tsx`: opened on demand, read again with the timeline; comma list in the correction form (R3, R8).

Built on spec 130. Rollback: revert the commit; no data changes.

## Slice B

1. Migration `0063_care_food_decisions` after `0058`, and its grant in `runtime_role.py`. Numbers 0059 to 0062 are claimed by
   other work; whichever merges second follows the other.
2. `care_foods.overview` (R10 to R13, R15), still pure. `care_journal.food_facts` reads for both routes.
3. `POST /api/v1/care/foods/decide`: write authority and journal lock, then the comparison (R12, R14, R16).
4. `meal` on a feeding entry, in the snapshot: no migration. The reader keeps "carrots and chicken for lunch" as one meal (R9).
5. `CareFoods.tsx`, moved out of `CarePanel.tsx`.

Rollback: revert the commit. The table stays while it holds a decision.
