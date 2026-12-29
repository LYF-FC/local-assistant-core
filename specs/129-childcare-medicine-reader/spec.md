# Spec 129: the childcare reader and medicines

Task F1 of the coordination thread, claimed on 28 December 2026. Synthetic engineering only. No migration, database grant or role
changes. It gives no medical advice, activates nothing and accepts no gate.

## Problem

The text reader (spec 121) proposed some medicine entries as ready to save when they were wrong or incomplete: the name was
dropped, planned doses counted as given, and impossible amounts passed. A parent confirms every entry, but a tired one will
tap through.

## Requirements

- R1. A known medicine name in the text is kept. If one line names two different medicines, neither is picked.
- R2. A medicine without a name is never ready to save. The card asks for the name. Saving without it takes a deliberate tap,
  and the card then says what will be missing. This also holds when the parent chose "Medicine" as the type.
- R3. A planned, due, intended or instructed event, a question, and a dose the parent is unsure of are never proposed as
  done. The card asks what to save, with "observation" first, in English, French and Spanish.
- R4. A value far from the usual is shown again and kept only on "Yes": medicine above 20 ml, 1,000 mg, 1 g or 40 drops, a
  bottle above 350 ml, a temperature outside 34 to 42 °C. **These limits catch typing mistakes. They are not dose limits,**
  and an amount below them is not said to be right.
- R5. Amounts and times after a comma stay with their event: "Doliprane, 2,5 ml, à 8h" is one entry.
- R6. When one time is written after two medicines, the time of the first is asked instead of being set to now.
- R7. The "same entry or separate dose?" question treats a brand and its substance as the same medicine.
- R8. A dry diaper is recorded as dry.

## Decision

The first post of the thread expected a question for "la couche était sèche". The journal already has the value "dry", so
recording it is exact and a question would add nothing.

## Known limits

- The word lists are finite. A phrase that none of them covers can still be proposed as done. The parent's confirmation stays
  the last check.
- Some true entries now ask, for example "he had to take paracetamol". That is the intended side to err on.
- Medicines outside the short list are asked by type, then by name.

## Open for the owner

The two parents are compared within 30 minutes only (spec 121, Q1). If one gives paracetamol at 14:00 and the other at 15:00,
nothing is asked, while the same parent would be asked for 4 hours. Should both parents have the 4-hour question for medicines?
