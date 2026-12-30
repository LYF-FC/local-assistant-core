# Spec 130: ask both parents about a repeated medicine

Owner decision of 28 December 2026: "It should ask same dose or a new one over 4 hours for both parents." Built on spec 129.
Synthetic engineering only. No migration, database grant or role changes. It accepts no gate.

## Requirements

- R1. An exact-time medicine entry is compared with the live exact-time medicine entries of **both** parents within 4 hours before
  or after it.
- R2. It asks when the two are the same medicine (spec 129, `medicine_identity`) or when either name is missing.
- R3. For the other parent's entry the question is "Is this the same dose, or a new one?". "Same dose" uses the existing merge
  with its conflict review; "New dose" saves a new entry. Nothing is saved, merged or refused by itself.
- R4. The closest entry in time is the one asked about, whoever made it.
- R5. Within 30 minutes the other parent is still asked about any medicine, and other entry types keep their 30 minutes.
- R6. The wording says nothing about amounts, intervals or safety.

## Known limits

- Medicines saved with a date only or without a time are not compared over 4 hours: there is no time to measure from.
- Two entries of the same medicine confirmed together in one batch are not compared with each other.
- **No question does not mean that a dose is safe.** Butler does not know doses or intervals.
