# Spec 086 convergence

- Agreed scope: monthly day-of-month rules and exception dates, as clarified in `spec.md`.
- Implemented: `backend/app/routine_contracts.py`, `frontend/src/routines-api.ts`, `frontend/src/RoutinesPanel.tsx`. No migration, route, worker or permission change.
- Tested: unit, disposable PostgreSQL integration and frontend tests on synthetic data; the browser case runs in the hosted `containers` job. Run results are recorded in the pull request.
- Not covered: no restore-drill fixture with a monthly or exception rule; no browser case that saves, reloads and corrects a monthly routine; the old build was not run against new data.
- Open: holiday, yearly and ordinal rules, delegated recipients, calendar coupling, external delivery.
- State: branch engineering, synthetic only; not merged, verified or accepted.
