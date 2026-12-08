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

Plan and tasks are in [tasks.md](tasks.md); results and limits in [convergence.md](convergence.md).

Calendar coupling, delegated recipients, holiday/yearly rules and external delivery stay open.
