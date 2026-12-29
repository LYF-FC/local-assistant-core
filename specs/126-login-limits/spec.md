# Spec 126: login limits that slow guessing without locking the family out

Synthetic engineering only. No migration, database grant or role changes. Requested by the owner on 28 December 2026
("Yes, start on external access and login lockout fix"). It accepts no gate.

## Problem

Every password sign-in was counted, successful ones included: five in 15 minutes refused the account for the rest of the
window, and 30 refused everybody behind one address. Behind Docker Desktop and a reverse proxy all visitors can share one
address, so one stranger, or a parent signing in on several devices, could lock the family out.

## Requirements

- R1. Only failures count. A successful sign-in leaves no trace in either counter and clears the account's failures.
- R2. An account is never locked. Four failures are free. After the fifth, the next attempt waits 5 seconds, then 10, 20,
  40 and at most 60. Fifteen minutes without a failure clears the count.
- R3. An attempt made during a wait is refused before any password is checked, is not counted and does not prolong the wait.
  `Retry-After` gives the seconds that remain, and the sign-in page shows them.
- R4. Known, unknown and disabled accounts behave alike.
- R5. One address has 100 failures per 15 minutes across all accounts. The window opens with the first failure. An attempt
  refused by this limit is not counted either, and `Retry-After` gives what is left of the window.
- R6. An approved, unexpired browser (spec 122) has its own two counters, only while OIDC sign-in is on. Its cookie grants
  nothing. A pending, revoked, expired or invented cookie uses the shared counters.
- R7. Counting is atomic: parallel guesses cannot share a free attempt.
- R8. `python -m app.manage … unlock --slug <account>` clears one account's failures, writes an audit event and removes
  counters untouched for a day.

## Known limits

- Sustained guessing at one account is held to about one password a minute. Passwords have at least 14 characters.
- A stranger who keeps guessing an account can keep browsers that are not approved waiting up to a minute. Approved
  browsers are unaffected.
- The restricted role may not delete counters, so old ones stay until `unlock` is run. New rows are bounded by R5.
- The OIDC routes keep their own limits from spec 122.
