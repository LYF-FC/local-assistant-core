# Spec 149: a handover for the other parent and a page for the doctor

**Status:** design, 31 December 2026. Nothing is built. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

**Approval needed to build:** none. No migration, grant, role or model.

## Handover

- **R1** "Since I left" shows what happened since a time the parent picks: 2 hours, this morning, last night, or a clock time.
- **R2** It fits one phone screen: last meal and milk, last diaper, sleep so far and whether the child is asleep now, every medicine with its time and amount, temperature, symptoms, and what is due next.
- **R3** Medicines are always complete, never summed up. If a list is cut, it says how many are missing.
- **R4** What is not recorded is named: "No diaper recorded since 11:20". It is never "no diaper".
- **R5** "Copy" gives the same text for a message to a grandparent or a nanny. It is the parent who sends it. The page says that a copy cannot be taken back.

## For the doctor

- **R6** The parent picks a period (default 14 days) and the parts to include. Notes and moods are off until chosen.
- **R7** One or two printed pages: symptoms and temperatures by day, medicines with dates and amounts, feeding and sleep as daily totals with the number of days that have entries, weight and length, vaccines.
- **R8** Each part says "as recorded by the parents" and lists the days without entries. No interpretation, no curve against other children.
- **R9** The parent adds up to five questions for the visit. They are printed and not stored.
- **R10** It prints or becomes a PDF through the phone. Butler keeps no copy. The audit says that a page was made and for which period.

## Build

`care_handover.py`: pure, on the calculations of spec 144. Two read routes, one panel, a print style.

## Proof

A synthetic fortnight with known totals; midnight, clock changes and voided entries; a medicine is never dropped; strangers refused; the print is read on paper size A4.
