# Spec 128: reminders and routines for the family installation

First slice of the family features planned as v0.0.4δ. The owner asked for reminders, notifications, routines and calendar
sync in family mode, and on 28 December 2026 told the author to start with reminders and routines ("You can start").
Synthetic engineering only. No migration, database grant or role changes. It switches nothing on and accepts no gate.
126 and 127 are used by PRs #181 and #182, which this spec does not need.

## Problem

People can already save reminders and routines on the family installation, but both workers refuse to start there, so nothing
is ever delivered or created.

## Requirements

- R1. Both workers start when `BUTLER_ENV=family_alpha`, on the restricted `butler_runtime` account only.
- R2. Development and test behave as before. Staging, production and any other account are refused before a pass.
- R3. Off unless the owner enables the Compose profiles. One `.env` line keeps both on across updates.
- R4. The two workers share one start-up check. A worker that contacts anything outside Butler must not use it: the
  notification, calendar and generic workers stay closed.
- R5. The rules of specs 047 and 055 are unchanged: quiet hours, daily limit, one task per routine and date, no flood after
  downtime, current permissions checked at delivery.
- R6. A pass that fails because the database is unavailable does not end the loop.
- R7. The owner guide covers switching on, checking, switching off, and stopping both before a restore.

## Out of scope

Phone notifications, email, calendar sync, childcare reminders, and any change to the limits.

## Open for the owner

- A person can create 10 routines in total, and a forgotten one still counts. That may be too few for daily family use.
- Nothing stops the workers by itself after a restore. The effect stays inside Butler, so this spec relies on the guide.
