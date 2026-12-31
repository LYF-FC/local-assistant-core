# Spec 146: correct an entry by saying it

**Status:** the first slice (word rules) is built on a branch, 31 December 2026. Synthetic evidence only; not merged or activated. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

**Approval needed to build:** none. No migration, grant or role.

**First slice: word rules only.** They answer at once and need no model. What they do not recognise as a correction is read as an entry, as before. A local model for freer sentences is a later slice, once real use shows which ones are missed.

## What the parent sees

- **R1** "No, it was 150", "the last nap ended at 3", "delete the diaper at 10", "it was the other parent's Doliprane, not a new one" work in the same box.
- **R2** Butler shows the entry it means, before and after, with **Change** and **Cancel**. A correction is never saved at once, even with spec 145.
- **R3** "Same lunch as yesterday" and "same bottle again" propose a new entry with those values and the time of now. It goes through the usual review.
- **R3b** One tap says "It is a new entry" when Butler took an entry for a correction. The opening "no" or "sorry" then gets no card of its own, everything else does, and nothing is saved at once.
- **R4** If two entries fit, both are shown and the parent picks. If none fits, Butler says so and changes nothing.

## How it works

- **R5** Code reads what kind of change it is, which words describe the entry and what the new value is, and finds the entry among the last 48 hours. If any word of the new value is not understood, nothing is offered: the entry is shown with "Open".
- **R5b** "It was 150, not 180" is offered only if the entry says 180. The old value counts with its unit (5 mg is not 5 ml) and, for a time, with its half of the day (7 am is not 19:00). An hour that can be two times of the day is offered as both.
- **R5c** The words that name the entry must all be understood and name one kind and one time. "The diaper at 10 and at 13:00" or "the bottle from Monday" offers no entry at all; Butler asks for one entry with one time. Every word that tells entries apart counts (meal, bottle or breast, wet or dirty, medicine, nap), and two that cannot both be true ("the lunch and dinner", "the wet dirty diaper") are asked as well.
- **R6** "No, it was ..." right after a save means that parent's own last save, never the other parent's. After ten minutes the entry has to be named.
- **R7** The change is the existing correction or void, with its history and its check that nobody changed the entry in between.
- **R8** A changed medicine amount shows both amounts in full and repeats the duplicate check.
- **R9** Only food, diapers and care are copied. Never a medicine, a temperature, a sleep or a note.

## Proof

30 invented corrections in three languages; the wrong entry is never changed without being shown; two parents correcting at the same moment; numbers that look alike (15 and 150); strangers refused.
