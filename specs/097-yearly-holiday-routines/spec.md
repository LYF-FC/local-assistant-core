# 097 — Yearly routines and household holiday dates

## Specify

Extend the finite routine rules of [spec 055](../055-recurring-routines/spec.md) and [spec 086](../086-routine-monthly-exceptions/spec.md) with a `yearly` frequency and a small, user-entered holiday list per scope. Synthetic data only. No holiday service, calendar feed, connector, model, provider call or outbound side effect; no new authority beyond one new table (see Persistence). This is an additive ORG-03 increment and promotes no status.

## Clarify (settled here, before coding)

- **Yearly selector.** A new `months` field holds distinct integers 1–12 (at most 12), stored sorted. It is required for yearly rules and refused for every other frequency, like `weekdays` for weekly. The day of the month reuses `month_days` (1–31), which is now required for monthly **and** yearly rules and refused otherwise. A yearly rule matches every selected month × selected day.
- **Interval.** `interval` (1–4) applies to yearly rules and counts calendar years from the year of `starts_on`. Because a rule never spans more than 366 days, it only matters when a rule crosses a year boundary; it is kept so all frequencies share one rule shape.
- **Bounds.** The finite window stays at most 366 days, so a yearly rule inside it yields at most one occurrence per selected month × day pair in each of at most two years. Plan size, the 400-receipt limit and the 65000-byte limit are unchanged.
- **29 February.** A date that does not exist is not generated: day 29 in month 2 produces an occurrence only in leap years. It is never clamped to 28 February or moved, matching the monthly "no substitute" rule of spec 086. A rule left with no future real occurrence keeps the existing 422 `routines.invalid_plan`.
- **Exceptions.** Exception dates still remove a date from the plan before anything else and leave no receipt. A date that is both an exception and a holiday is therefore an exception: no receipt.
- **Holidays apply to every frequency** (daily, weekly, monthly, yearly), not only yearly.
- **Holiday semantics: skip and record, never shift.** When the worker reaches a planned date that is a holiday of the routine's scope, it creates no task and no reminder and writes the usual one receipt per routine/local date with the new outcome `holiday`. Nothing is moved to another day. The receipt appears in the occurrence page, the history export and the briefing like any other outcome, so a skip is never silent. A holiday wins over `created`, `missed` and `dst_gap` for that date.
- **When a holiday applies.** Holidays are read when the worker processes the date, not when the routine is saved, so the current list decides. A holiday added after a date was processed does not change that receipt (receipts are sealed). Previews do not mark holidays; the screen says so.
- **Holiday list.** One list per scope key (`household_shared`, `member_a_private`, `member_b_private`), so the shared list is the household's and a private list is that member's only. Any current member of the scope may add or remove dates: the same authority as the other routine routes (session, CSRF, current scope grant). Technical administrators gain nothing.
- **Holiday caps and states.** At most 64 dates per scope. A date must lie between yesterday and 1830 days ahead (UTC calendar date). Errors use the existing bounded bodies (`Access denied`, or `Too many attempts` for 429): 422 `routines.invalid_holiday` (out of range), 409 `routines.holiday_exists`, 404 `routines.holiday_not_found`, 429 `routines.holiday_limit`, plus the usual 401/403 session, CSRF and scope denials.
- **Audit.** Every add and remove writes one `routines.holiday_added` / `routines.holiday_removed` audit event with the date and the resulting count, in the same transaction.
- **Existing routines.** Unchanged. Plans saved before this change lack `months` and are read as an empty list. No backfill. Existing routines are not re-planned; the holiday list affects them from the next worker pass.

## Interface

- `POST /api/v1/routines/holidays/query` `{scope}` → `{schema_version:1, scope, limit:64, items:[{date, created_at}]}` sorted by date.
- `POST /api/v1/routines/holidays/add` `{scope, date}` → 201 with the same list.
- `POST /api/v1/routines/holidays/remove` `{scope, date}` → 200 with the same list.
- `frequency` accepts `yearly`; `months` is added to the rule values. Receipts and briefing items may carry outcome `holiday`.

## Persistence

Migration `0045_routine_holidays` adds table `routine_holidays` (scope key, date, creator, creation time; unique per scope and date; scope check), a trigger capping a scope at 64 rows under an advisory lock, and widens the receipt outcome check with `holiday` (no task). The runtime role is granted SELECT, INSERT and DELETE on the new table only (no UPDATE, no TRUNCATE). That grant is a new database authority and needs the owner's approval before merge; see convergence. Downgrade drops the table and restores the old outcome check, which the database refuses while any `holiday` receipt exists.

## Not in scope

Delegation, calendar coupling beyond the new outcome label, external channels, real holiday data, shifting to the next working day, preview marking of holidays.

Plan and tasks are in [tasks.md](tasks.md); results and limits in [convergence.md](convergence.md).
