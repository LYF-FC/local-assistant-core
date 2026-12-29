# Plan: spec 140

1. Migration `0064_care_medicine_plans` after `0063`, two models, one grant statement. If the document work merges first, this
   migration moves behind it.
2. `care_medicines.py`, pure: reminders of a day, which dose answers which, next time, course (R4, R8 to R16).
3. `care_reminders.py`: routes `/care/reminders`, `/reminders/mark`, `/plans`, `/plans/history`, `/doses` (R2, R5, R17 to R19).
4. `Medicine` gains `plan` and `slot`, both or neither.
5. `CareReminders.tsx` and `care-reminders.ts`. The list is read again after every save and every five minutes.

Rollback: revert the commit. The tables stay while they hold a row; doses stay in the journal.
