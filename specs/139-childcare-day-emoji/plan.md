# Plan: spec 139

1. `care_types.Mood.day_emoji` with its check (R5); `care_journal.day_emoji` in the timeline answer (R1, R3).
2. `care-emoji.ts` saves or corrects (R2, R3); `CareDayEmoji.tsx` shows the choice; `care-summary.ts` leaves it out (R4).

Built on spec 138. Rollback: revert the commit; entries stay readable.
