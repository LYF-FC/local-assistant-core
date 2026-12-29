# Spec 134: childcare food history

Owner direction of 29 December 2026: build the rest of the spec 121 scope, in this order: shared reminders, food, import, visual
summary, voice. This is the food part, in two slices. Slice A is built here. Slice B is a design and waits for the owner.
Synthetic data only.

## Slice A: what was eaten, and when (no migration, grant or role change)

- R1. A parent of the journal can open a list of foods taken from live entries. Voided entries do not count; corrected ones count as corrected.
- R2. It shows up to five foods not eaten for the longest time, foods eaten once so far, and foods whose date is unknown.
- R3. A food whose latest serving was followed by a noted symptom, the same day or the next, is shown apart and never among
  the five. The screen says that only the dates match.
- R4. It states facts. It never proposes a food, an amount, an age or an allergen, and never says a food caused something.
- R5. The same food written differently is one food: accents, capitals, a plural "s", and small words such as "some" or "un peu de".
- R6. Access, refusals and audit are those of the timeline. The audit names no food. Nothing is stored.
- R7. When only the most recent 5,000 meals or symptoms were read, the screen says so.
- R8. The food names of an entry can be corrected on the phone, separated by commas. Until now they could only be voided.

Limits: foods are read only from sentences such as "ate", "a mangé" or "comió". "Lunch: carrot, chicken" gives no food today. A
reaction written as an observation, not as a symptom, is not matched. Different words for one food ("courgette", "zucchini")
are two foods. A list shows at most 100 foods.

## Slice B: follow-ups (design, not built)

From spec 121: a new food at lunch is due again at the second lunch after the first offer; a possible reaction pauses it until a
parent resumes it; an excluded food stays out until a parent brings it back.

Slice A cannot do this safely, because pausing, resuming and excluding are decisions to remember. They need one append-only table:

| Table | Holds | Runtime rights |
|---|---|---|
| `care_food_decisions` | journal, food as shown and as compared, action (`paused`, `resumed`, `excluded`, `brought_back`), parent, time, the entry that led to it | SELECT, INSERT |

- The current state of a food is its latest decision. Nothing is updated or deleted.
- A symptom within a day of a new food **proposes** a pause. Until a parent answers, the food is treated as paused.
- Lunch: Butler asks "Was this lunch?" when the parent did not say so. It does not work out protein content by itself.
- "Due again" appears in the journal only. No notification.
- The migration follows the last one on `main` at that time. Downgrade is refused while a decision exists. The export gains the
  decisions.

Questions for the owner: may the table and its two rights be added, and is an unanswered possible reaction a pause (proposed: yes)?
