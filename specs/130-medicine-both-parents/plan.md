# Plan: spec 130

1. `care_journal.find_candidate`: one 4-hour medicine query without the author filter, added to the 30-minute rule.
2. `CarePanel.duplicateQuestion`: wording for the other parent's medicine.
3. Tests: journal rules, and the question on the second parent's phone screen.

The query has no row limit, because a cut without an order could hide the closest dose; 4 hours of one journal hold few rows.
Rollback: the previous version. No stored data changes.
