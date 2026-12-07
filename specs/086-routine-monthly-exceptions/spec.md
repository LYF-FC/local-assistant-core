# 086 — Monthly routines and exception dates

## Specify

Extend the finite routine rules of [spec 055](../055-recurring-routines/spec.md) with a monthly frequency and explicit exception dates, using synthetic data only. This is an additive ORG-03/CORE-11/REM-01 increment with no new authority, delivery path, model, provider or status promotion.

## Clarify

- `frequency` adds `monthly`. `month_days` holds distinct integers 1–31, is stored sorted, and is required for monthly rules and refused otherwise. Negative values, ordinals, holidays and yearly rules are not supported.
- Monthly interval 1–4 counts calendar months from the month of `starts_on`. A month without a selected day has no occurrence for it; the date is never clamped or shifted.
- `exceptions` is an optional list of distinct dates inside `[starts_on, ends_on]`, stored sorted, and applies to every frequency. Excluded dates are absent from the plan and get no receipt. A date with no occurrence may be listed and has no effect.
- Bad values get the existing sanitized 422. A rule left with no future real occurrence keeps `routines.invalid_plan`.
- Preview, authorization, cursor, receipts, local-date idempotence, DST handling, the 24-hour late rule, lifecycle actions and all quotas are unchanged.
- Plans saved before this change lack both fields and are read as empty lists, so no data rewrite is needed.

## Plan

Rules live in `routines.data` JSONB. Migration `0027_recurring_routines` was reviewed: its CHECK constraints cover version bounds, scope, state/content and occurrence revision/outcome, and its triggers cover plan shape, length (1–366), size (65000 bytes), cursor and identity. No constraint or trigger mentions `frequency`, and no later migration adds one. **No migration is added.**

The change is confined to the rule contract/resolver, the strict browser parser and editor, tests and [routine documentation](../../docs/RECURRING_ROUTINES.md). Routes, worker and persistence code are unchanged.

Rollback limit: code from before this change rejects the two new stored fields when resuming a routine and cannot parse monthly rules, while its worker would still follow an already saved plan. Pause or forget routines saved by this version before rolling back.

## Tasks and acceptance

1. Short months (28/29/30/31 days), interval alignment and exception removal on all frequencies.
2. Mutual exclusion of weekdays and month days, and refusal of malformed month days or exceptions.
3. Monthly missed/created receipts, pause/resume, correction and forget through the existing worker; one task under concurrent workers on disposable PostgreSQL.
4. Browser parser negatives, legacy-plan reading, and preview listing of excluded dates and months too short for a selected day.

Calendar coupling, delegated recipients, holiday/yearly rules and external delivery stay open.
