# 098 — Ordinal routine recurrence ("Nth weekday of the month")

## Specify

Extend the finite routine rules of [spec 055](../055-recurring-routines/spec.md), [spec 086](../086-routine-monthly-exceptions/spec.md) and [spec 097](../097-yearly-holiday-routines/spec.md) with an `ordinal` frequency: for example the second Tuesday or the last Friday of selected months. Synthetic data only. No migration, new table, grant, route, worker, connector, model or outbound side effect. An additive ORG-03 increment that promotes no status.

## Clarify

Taken from the slice brief (the Gate 5 outstanding item "ordinal recurrence"); no separate owner decision names this slice, so the pull request asks the owner to confirm the scope and these points:

- The frequency value is `ordinal`.
- `nth` is an integer 1–5, where **5 means "last"**. `weekday` is the ISO weekday 1 (Monday) to 7 (Sunday). Both are strict integers, required for ordinal rules and refused (non-null) for every other frequency.
- The existing `months` field says which months the rule applies to. It is required (1–12 distinct values) for ordinal rules, as for yearly. "Every month" is all twelve.
- `weekdays` and `month_days` are refused for ordinal rules.
- Household holidays behave as in spec 097: skip and record a `holiday` receipt, never shift. The same worker code does it.
- The finite window stays at most 366 dates.
- The browser form mirrors the existing monthly and yearly fieldsets.

Proposed by A3 (the brief did not say) and awaiting owner confirmation:

- **Interval.** `interval` (1–4) counts calendar months from the month of `starts_on`, as for monthly rules, and `months` then filters those months. This is the usual calendar-rule reading (monthly interval with a month filter). It differs from yearly rules, where the interval counts years. A combination that leaves no future date is the existing 422 `routines.invalid_plan`.
- **"Last" rather than "fifth".** Because 5 is "last", every selected month has the date: in a month with four of that weekday it is the fourth. There is no way to ask for "a fifth weekday only when it exists".
- **Stored shape.** `nth` and `weekday` are written into plan values only for ordinal rules, so plans of the other frequencies keep the exact shape they had before this change. Missing fields are read as null.
- **Exceptions, start date, DST.** Unchanged: exception dates are removed first; a local time skipped by a clock change stays an explicit gap; an ordinal date before `starts_on` or after `ends_on` is not generated.

## Interface

`frequency` accepts `ordinal`; rule values gain optional `nth` and `weekday`. Routes, responses, receipts and audit events are otherwise unchanged.

## Persistence and rollback

Rules live in the routine's JSONB data; no migration. Before rolling code back past spec 098, forget every ordinal routine: older code and the older browser parser do not accept the frequency (as for monthly in spec 086, a paused one still breaks the old list).

## Not in scope

Nth weekday of the year, an explicit "last" flag, several nth/weekday pairs in one rule, delegation changes, calendar writes, external delivery, preview marking of holidays, status records.
