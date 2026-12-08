# Spec 088 convergence

- Agreed scope: as clarified in `spec.md`.
- Implemented: the frontend files listed in `tasks.md`. No backend change.
- Tested: frontend unit tests with a mocked API; `frontend/e2e/approvals.spec.ts` on a real disposable stack with synthetic accounts in the hosted `containers` job (some cases replace or hold one response); existing backend approval unit and PostgreSQL tests, unchanged. Run results are recorded in the pull request.
- Differences from the planner's scope note: status records are updated here because `AGENTS.md` requires it; every scope holder, not only an owner, can decide; the browser spec also runs in CI; a 409 is reported as refused with the reread status, not as unknown; added the unsafe-number approve block and cancelling a just-approved request; the cross-scope browser case redirects one read to another member's id, because the screen cannot reach an ungranted scope.
- Not covered: `frontend/browser/attention-inbox.spec.ts` is not run by CI; tampering is exercised only through a replaced 409, mocked hash and policy mismatches in the unit tests and the existing backend tests; no physical phone or private host; no finance or technical-scope screen.
- Open: infrastructure status, remaining search, real authority binding, and the owner's decision on whether this satisfies the Gate 2 "pending approvals" wording.
- State: branch engineering, synthetic only; not merged, verified or accepted.
