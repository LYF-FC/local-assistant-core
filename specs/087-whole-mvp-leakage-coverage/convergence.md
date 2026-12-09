# Spec 087 convergence

Branch engineering on `work/spec087/muse-publish-draft`. Test only; not merged, not verified on a host, not accepted by the owner.

## Requirements and where they are met

1. The 13 entries are swept and requested by negative actors on SQLite: `backend/tests/mvp_leakage_inventory.py`, `test_mvp_leakage.py` (`test_every_swept_route_was_requested`).
2. A control fails if an operation is again an uncovered limitation: `backend/tests/test_mvp_leakage_inventory.py`.
3. The same sweeps and the boundary scenarios run on the restricted PostgreSQL role: `backend/tests/integration/test_mvp_leakage_postgres.py`.
4. The existing sensitivity controls are unchanged and pass: `backend/tests/test_mvp_leakage_controls.py`.
5. Each Clarify status (404 for reads and cancel, 403 for a shared filing request and for shared document archive/extract, jobs scope-based) is asserted by the adapters in `backend/tests/mvp_leakage_support.py`.

## Evidence (separate facts)

- Implementation: tests only; no application, route, migration or UI change.
- Merged: not merged.
- Tested: SQLite leakage, control and inventory tests; the restricted-role PostgreSQL file on a disposable PostgreSQL 17; hosted CI on the pull request head named in its description. Inventory on the merged tree: 138 operations, 106 swept, 10 credited, 22 excluded, no uncovered limitation.
- Sensitivity: removing the owner filter of notification history and listing, filing history, query and cancel, the job read-scope filter, the per-requester idempotency lookup, the approval consume check, the calendar declare and owner checks, the document write-owner check and the filing owner check each makes the sweep fail.
- Verified, accepted: neither. Gate 1 stays open.

## Known gaps

- The jobs replay branch that compares the stored job's scope with the caller's current grants is not reached by any sweep case.
- Test-only seams: notification seeding patches the clock and the reminder policy document.
- No browser or timing coverage.
