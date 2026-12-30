# Spec 139: one emoji per day in the childcare journal

Requested by the owner on 29 December 2026: keep every emoji the parents write, and give each day one emoji. Synthetic data only.

- R1. A day shows at most one emoji beside its date. The parents choose it from a short list; Butler never chooses or suggests one.
- R2. Both parents see it and either can change it. The change corrects the day's entry, so the history keeps the earlier choice.
- R3. If the other parent has just chosen one, the new choice replaces it instead of adding a second. If two were saved from old
  screens, the one written last is shown.
- R4. It is not a mood, a symptom or a diaper: it is not counted in the day summary, and "no poo" beside a date records nothing else.
- R5. The server accepts pictures only, no letters, digits or markup, at most 16 characters. Emoji in notes stay as typed.
- R7. A food keeps the emoji the parents typed with it, and "carotte 🥕" and "carotte" are one food in the history. The name
  shown is that of the latest dated meal, with a fixed order for equal days (a finding on spec 134).
- R6. Access, history, voiding and export are those of the journal. No migration, grant or role change.

It is stored as an optional value of a dated mood entry, inside its existing snapshot. It can be removed by voiding that entry.

Out of scope: a calendar of emojis, and an emoji chosen from the day's entries.
