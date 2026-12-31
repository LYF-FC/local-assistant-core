# Spec 145: save everyday entries at once, with Undo

**Status:** built on a branch, 31 December 2026. Synthetic evidence only; not merged or activated. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

**The owner decided on 31 December 2026: yes.** Until then nothing was saved without a tap on Save. No migration, grant or role.

## What the parent sees

- **R1** Each parent can switch on "Save everyday entries at once". It is off until that parent does so.
- **R2** Clear feeding, diaper, sleep and hygiene entries are then saved as soon as they are read. A bar shows what was saved, in full, with **Undo** and **Change** for each.
- **R3** The bar stays until it is closed or the next text is read. After that, the entry itself offers "Void" as today, without a time limit.
- **R4** Everything else waits for Save as today.

## What is never saved at once

- **R5** Medicines, vitamins, vaccines, temperatures, symptoms, growth and appointments.
- **R6** Any entry with an open question or a possible duplicate.
- **R7** An entry the model read and the rules did not confirm in kind and numbers.
- **R7b** An entry with a note, or without a known time.
- **R8** An entry whose time is more than 24 hours ago.
- **R9** If one entry of a text has to wait, the clear ones are saved and the others stay in the review.

## How it works

- **R10** The page sends the same confirmation as the Save button, so locks, duplicates, history and audit do not change. The server checks the kind, the time, the note and duplicates again and refuses what does not qualify. R7 is decided by the server when it reads the text; the page only passes that on, as it does for a tap on Save.
- **R10b** If the answer is lost, the page says so and offers "Check and finish", which sends the same key again. It can never save twice.
- **R11** Undo is the existing "void": the entry leaves the timeline and stays in the history. Butler gets no right to delete.
- **R12** The history says "saved at once", so it can be told from a checked entry.
- **R13** The switch is kept on the phone. It is a habit of one person, not a rule of the journal.

## Proof

Each excluded kind is refused by the server even if the page asks for it; both parents saving the same event; Undo twice, after a correction and by the other parent; a lost connection neither saves twice nor hides the result.

## Measure after two weeks

How many were undone or corrected. If it is more than 1 in 20, the owner should turn it off.
