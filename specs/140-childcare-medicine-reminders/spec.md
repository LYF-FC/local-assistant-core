# Spec 140: medicine and vitamin reminders

Owner decisions of 29 December 2026: these reminders come first; Claude chat owns the design review and the build; the two tables
below with their two rights are approved; planned vaccines are listed two weeks before. Based on spec 121, on A2's design
and on A5's acceptance cases. Synthetic data only. Nothing is activated for the family.

## Plans

- R1. A plan is one medicine or vitamin: name, optional amount with its unit as written, first day, optional last day, and
  when: fixed times, once a day at any time, or only when needed. A last day before the first, an amount of zero and two
  medicines in one name are refused.
- R2. Either parent of the journal writes, changes, stops or starts it again, for both. Every version stays.
- R3. An instruction is optional and separate: its source, the shortest time between two doses, the most in 24 hours, the
  weight it is for, and words. The parent ticks that it was checked, and the server refuses a new
  or changed instruction, name, kind, amount or unit without that statement. A new schedule is no new check. Butler proposes
  none of these numbers.
- R4. The screen shows the first and last reminder, how many there are, the days left, "last day" and "finished", by the
  journal's own midnight. A plan never extends itself.

## Reminders

- R5. Both parents see one list: today's reminders, those of yesterday that are open, and who gave or cleared what.
- R6. "Given" puts the dose in the usual review, with the plan's amount, linked to its reminder. When the reminder is more than
  half an hour old, the time is asked. The usual question "same dose or a new one?" covers two parents at once.
- R7. "Clear" hides a reminder for both, says that no dose was recorded, and can be undone. It is never a dose. A dose
  recorded afterwards is a dose.
- R8. A dose typed or dictated without a link answers a reminder only when there is one possible answer: the same name, one
  plan, one reminder within 90 minutes, or a once-a-day plan on that day. Anything else is asked: which reminder, or none.
  Another name of the same substance is always asked.
- R8a. After a change of product, a dose answers a reminder only if the plan named that product when the reminder was due, when
  the dose was given, or when a parent linked the two. A product the plan took on later never answers for an earlier dose;
  such a dose is asked. The link dates from the version of the entry that chose the reminder; editing a note or an amount is no
  new link.
- R9. A reminder nobody answered is "not recorded", never "missed". Correcting or voiding a dose changes the list at once.
- R10. A reminder keeps the plan as it was when it was due: its name, amount, "Given" state, dose review and history do not
  follow a later change, and the screen says that the plan has changed since. A time that had passed when a version was
  written is no reminder. A reminder that a change took away is shown only if it had been given or cleared.

## Next possible time

- R11. Shown only from a shortest time a parent entered, and the last dose with an exact time. A schedule, or a daily maximum
  alone, gives none. With both, the later of the two counts.
- R12. Doses of both parents count, and so do other names of the same substance (the list of spec 129). That can only move
  the time later. An instruction is never used for another plan.
- R13. If a recent medicine entry has no name, names two medicines, or has no exact time, no time is shown and the entry is
  named instead.
- R14. The words repeat what was entered. Butler never says that a dose may be given.
- R15. When the journal holds a newer weight than the instruction names, the plan says so. Nothing is recalculated.

## Vaccines and history

- R16. A planned vaccine with a date (spec 138) is listed from 14 days before until it is given. It can be cleared; it stays
  planned. An imported one follows the same rule, unless its date had passed when it was imported (spec 136, B9).
- R17. Doses and cleared reminders can be read by plan and by dates, up to one year at a time.
- R18. An action on an old view is refused and nothing is saved. The same request twice is one.
- R19. Access, refusals, lock and audit are those of the journal. The audit holds ids and actions, never a medicine.

## Database (migration 0064)

| Table | Holds | Runtime rights |
|---|---|---|
| `care_medicine_plans` | one version of a plan: content, active or stopped, parent, time | SELECT, INSERT |
| `care_reminder_marks` | one "cleared" or "restored": plan or vaccine, day, time, parent, when | SELECT, INSERT |

Nothing is updated or deleted, and nothing due is stored. A dose is an ordinary medicine entry with an optional link to its
plan and reminder, in its snapshot. Downgrade is refused while a row exists. The export holds both tables. The database restore test
restores rows of both and checks what they mean. A full erase of a
journal, which does not exist yet for any childcare table, must include them, before `care_journal_members`. It is required before
family data is used.

## Differences from A2's design

- Two append-only tables with no UPDATE, instead of three with UPDATE. Doses are journal entries, not a second record.
- No stored states or worker: a plan is ahead, running or finished by its dates.
- The spec 129 names count only to move a time later or to ask. They never link a dose by themselves.

## Limits

- Only visible in Butler: no phone notification (spec 132). No stock, opening dates, leaflet reading or interactions.
- Every day or when needed; no "every other day" or "once a week" yet.
- An imported dose answers no reminder, also after a correction. It still counts for the next possible time, which it can only
  delay.
- Other substances given in between are not compared. Butler does not know which medicines go together.
