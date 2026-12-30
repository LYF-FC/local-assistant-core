# Spec 134: childcare food history

Owner direction of 29 December 2026: build the rest of the spec 121 scope, in this order: shared reminders, food, import, visual
summary, voice. This is the food part, in two slices. The owner approved the design of slice B, with its one table and two rights, on
29 December 2026.
Synthetic data only.

## Slice A: what was eaten, and when (no migration, grant or role change)

- R1. A parent of the journal can open a list of foods taken from live entries. Voided entries do not count; corrected ones count as corrected.
- R2. It shows up to five foods not eaten for the longest time, foods eaten once so far, and foods whose date is unknown.
- R3. A food whose latest serving was followed by a noted symptom, the same day or the next, is shown apart (a new food: R11) and never among
  the five. The screen says that only the dates match.
- R4. It states facts. It never proposes a food, an amount, an age or an allergen, and never says a food caused something.
- R5. The same food written differently is one food: accents, capitals, a plural "s", and small words such as "some" or "un peu de".
- R6. Access, refusals and audit are those of the timeline. The audit names no food. Nothing is stored.
- R7. When only the most recent 5,000 meals or symptoms were read, the screen says so.
- R8. The food names of an entry can be corrected on the phone, separated by commas. Until now they could only be voided.

Limits: foods are read only from sentences such as "ate", "a mangé" or "comió". "Lunch: carrot, chicken" gives no food today. A
reaction written as an observation, not as a symptom, is not matched. Different words for one food ("courgette", "zucchini")
are two foods. A list shows at most 100 foods.

## Slice B: follow-ups (migration 0063)

From spec 121: a new food at lunch is due again at the second lunch after the first offer; a possible reaction pauses it until a
parent resumes it; an excluded food stays out until a parent brings it back.

- R9. A meal can say which one it was: breakfast, lunch, snack or dinner. The reader takes it from the words and otherwise
  asks, optionally. It is never guessed from the time.
- R10. A food whose first offer was at lunch, and that was not eaten on another day since, is shown as due: at the lunch after
  the next one, then at the next lunch. A later offer at any meal ends it.
- R11. A symptom on the day of an offer or the day after opens the question "Pause this new food?". The food counts as
  paused until a parent answers. A food is new while it was offered on at most two days.
- R12. Either parent pauses, resumes, leaves out or brings back a food, for both. A decision answers the symptoms noted before
  it; one noted later opens the question again.
- R13. A paused, left-out or questioned food is in no other list. Every other food is once in due, eaten once, eaten more
  often or symptom noted; the five longest ago may repeat a food eaten once.
- R14. A decision on an old view is refused: the food's latest decision and the symptom shown are sent back and compared
  under the journal lock. The same decision sent twice is one.
- R15. When older meals were not read, no food is called new: nothing is due and no question opens.
- R16. The audit holds the action and the decision's number, never the food. The export holds the decisions.

| Table | Holds | Runtime rights |
|---|---|---|
| `care_food_decisions` | journal, number, food as shown, action (`paused`, `resumed`, `excluded`, `brought_back`), parent, time, the symptom that led to it | SELECT, INSERT |

- Nothing is updated or deleted; a food's state is its latest decision. Downgrade is refused while a decision exists.
- One column fewer than the design: the compared form is worked out from the name, so a better comparison also applies to
  earlier decisions.

Limits: meals saved without "lunch", such as imported ones, start no follow-up. A symptom that has nothing to do with food, such as
teething, opens the question too. Butler does not judge protein. No notification: this is a list in the journal.
