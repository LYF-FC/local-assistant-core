# Spec 087 tasks

Recorded at review.

## Tasks

- [x] T1 Seeding fixtures for worker-produced records (`backend/tests/mvp_leakage_fixtures.py`)
- [x] T2 Five adapters: calendar-provider, document-storage, filing, jobs, notifications (`backend/tests/mvp_leakage_support.py`)
- [x] T3 The 13 inventory entries classified as swept (`backend/tests/mvp_leakage_inventory.py`)
- [x] T4 Control that fails on any remaining uncovered limitation (`backend/tests/test_mvp_leakage_inventory.py`)
- [x] T5 Page-boundary cases for the filing and notification listings (`backend/tests/test_mvp_leakage.py`)
- [x] T6 The same sweeps through the restricted PostgreSQL role (`backend/tests/integration/test_mvp_leakage_postgres.py`)
- [x] T7 Foreign mutations of shared records for filing request/cancel and document archive/extract (review fix)
- [x] T8 Gate entry and acceptance wording updated (`PROJECT_MASTER.md`, `docs/MVP_ACCEPTANCE.md`)

## Not done

- Owner acceptance of Gate 1; verification by anyone but the author and reviewers.
- Browser tests; timing and side channels; the local-folder filing request path; Work; real providers.
- The jobs replay guard for a requester whose scope grant was revoked is not exercised (the earlier replay case could not reach it and was removed).
