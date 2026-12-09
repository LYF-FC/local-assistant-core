# 088 — Approvals screen

## Specify

An Approvals view in the records workspace over the existing approval routes. It is a Gate 2 / CORE-08 / UI-01 increment that reads CORE-04 and CORE-05 records, with synthetic evidence only. No new route, permission, migration, authority, execution or status promotion.

## Clarify

- Visible to anyone holding `household_shared`, `member_a_private` or `member_b_private`, one scope at a time. Approvals in `finance_private` or `technical_admin` have no screen.
- It lists pending, unexpired, bound requests, 25 per page, with an explicit "Load more". Nothing is read until Load, or until an inbox card is opened (only the scope and id are passed; the request is read again).
- The detail shows status, action, expiry, payload hash, policy version and payload.
- Any current holder of the scope can approve or reject a pending request, including their own. Only the requester can cancel, while it is pending, or approved with its result still open. Each action needs a second confirmation and echoes the shown hash and policy version.
- There is no consume, create, resolved-history list or execution.
- No action is offered for an unbound request, one past its expiry by the browser clock (the server re-checks), or another action type. Approve is withheld when the payload holds a number the browser cannot show exactly.
- Success is shown only if the response has the expected status and the same hash and policy. On 409 the action is reported as refused, the request is read once, and controls stay withdrawn until it is opened again. 401, 403, 404 and 410 clear the screen, and 401 also signs out. Any other failure after a decision is an unknown outcome: the screen is cleared and nothing is retried.
- Content stays in memory and is cleared on a hidden tab or a scope, view or session change. Late responses are discarded. Unlike the inbox there is no time limit, so a withdrawn grant is noticed only at the next request.
- Server enforcement: decide and cancel require HTTPS, Host, exact Origin and CSRF, and check current scope membership. `validation.noop` is enforced when a request is created and when it is consumed, not by decide or cancel.
- The inbox approval card gains "Open in Approvals". This supersedes spec 071's "no approvals destination"; the spec 071 files stay as history.

## Out of scope

Consume, new action types, real authority binding, notifications or providers, infrastructure status, all-library search and host acceptance.

Plan and tasks are in [tasks.md](tasks.md); results and limits in [convergence.md](convergence.md).
