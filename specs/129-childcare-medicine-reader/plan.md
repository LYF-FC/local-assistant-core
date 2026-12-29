# Plan: spec 129

1. `care_types.py`: names that mean the same medicine, and `medicine_identity` (R1, R7).
2. `care_proposals.py`: name extraction, planned and unsure words, questions, amount checks, grouping of details, shared time (R1,
   R3 to R6, R8). The wire format is unchanged.
3. `care_journal.py`: the duplicate rule compares identities (R7).
4. `care-review.ts` and `CarePanel.tsx`: the name is required on the card (R2). Text fields are no longer trimmed while typing,
   which turned "vitamin D" into "vitaminD".

The server still accepts a medicine without a name, because the parent may choose that. Rollback: the previous version; stored
entries need no change.
