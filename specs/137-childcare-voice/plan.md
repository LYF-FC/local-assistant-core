# Plan: spec 137, slice A

1. `care_proposals.spoken`: rewrites spoken forms before reading, never what is shown or saved as a text (R5, R6, R8, R9).
2. `from_to`: one clear range becomes a start and a length; anything less plain is left for the existing questions (R1, R3, R4).
3. Lengths written with "h" are refused when they are a time of day (R2).
4. `listed_foods`: joins the pieces of one list before the text is cut into events (R7).

Built on spec 134 slice B. Rollback: revert the commit; no data changes.
