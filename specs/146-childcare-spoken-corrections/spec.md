# Spec 146: correct an entry by saying it

**Status:** design, 31 December 2026. Nothing is built. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

**Approval needed to build:** none beyond spec 143's relay. No migration, grant or role.

## What the parent sees

- **R1** "No, it was 150", "the last nap ended at 3", "delete the diaper at 10", "it was the other parent's Doliprane, not a new one" work in the same box.
- **R2** Butler shows the entry it means, before and after, with **Change** and **Cancel**. A correction is never saved at once, even with spec 145.
- **R3** "Same lunch as yesterday" and "same bottle again" propose a new entry with those values and the time of now. It goes through the usual review.
- **R4** If two entries fit, both are shown and the parent picks. If none fits, Butler says so and changes nothing.

## How it works

- **R5** The model says what kind of change it is, which words describe the entry and what the new value is. Code finds the entry among the last 48 hours and checks that the new value is in the parent's words.
- **R6** "No, it was ..." right after a save means that save. After ten minutes the entry has to be named.
- **R7** The change is the existing correction or void, with its history and its check that nobody changed the entry in between.
- **R8** A changed medicine amount shows both amounts in full and repeats the duplicate check.
- **R9** Copying never copies a medicine, a temperature or a note.

## Proof

30 invented corrections in three languages; the wrong entry is never changed without being shown; two parents correcting at the same moment; numbers that look alike (15 and 150); strangers refused.
