# Spec 138: childcare vaccine record

Requested by the owner on 29 December 2026: one place for every vaccine the child was given, with its date, name, doctor,
the doctor's address and phone, and the lot number; and a place for when the next ones are due. Synthetic data only.

- R1. A parent of the journal sees two lists: next (soonest first) and given (newest first), with every detail.
- R2. A form adds a vaccine. Only the name is required, and the date for one that was given. It goes through the usual review,
  so nothing is saved unseen and a likely duplicate of the other parent's entry is asked about.
- R3. A planned date is what the parents write. Butler never works out, suggests or checks a vaccination schedule, and says
  nothing about a vaccine being late beyond "the date has passed".
- R4. Only a planned vaccine may lie in the future. Marking it as given needs a day that has come.
- R5. A planned vaccine is never shown as something that happened.
- R6. Access, corrections, history, voiding and export are those of the journal. The audit holds no detail. The doctor's
  address and phone show only in this list, in the entry itself, in its history and in the export.
- R7. Entries saved before stay valid and count as given.

The details are new optional values of the existing vaccine entry, inside its stored snapshot. No migration, grant or role change.

Limits: no reminder (it belongs to the shared reminders, designed by A2); no photo of the health booklet; the text box still
understands only vaccines already given; at most 200 vaccine entries are listed.
