# 087 — Whole-MVP leakage sweep: the 13 remaining operations

## Specify

Extend the Gate 1 cross-user leakage tests ([acceptance matrix](../../docs/MVP_ACCEPTANCE.md)) to the 13 operations its route inventory listed as uncovered limitations, using synthetic data only. Test-only: no application, route, migration, contract or UI change, no new permission rule and no status promotion.

## Clarify

- Operations: calendar `provider`, `sync`, `sync-status`; document `archive`, `archive/status`, `extract`; filing `request`, `cancel`, `query`, `history`; job creation; notification `query`, `history`.
- Expected statuses are those the existing authority code and documents define. Calendar provider routes, filing and notifications are the creator's alone (another holder of the scope gets 404 for reads, history, queries and cancel; requesting a filing for another member's shared invoice is refused with 403 as owner-only); document archive and extraction are owner-only (404 for a private record, 403 for a shared one); a caller without the scope grant gets 403 and a missing or revoked session 401.
- Durable jobs are scope-based ([durable jobs](../../docs/DURABLE_JOBS.md)): every holder of the scope reads them. Only the requester may enqueue an approval (another holder 403, a non-holder 404). The sweep asserts this documented behavior; it does not make jobs creator-private.
- Filing and notifications have no by-ID read route, so their history route serves as the by-ID read.
- The provider store, PDF worker answer, archive root, filing destination and notification channel are synthetic and local. Seeding lifts quiet hours and the daily cap for its own deliveries only, so results do not depend on the time of day.

## Plan

Five adapters in `backend/tests/mvp_leakage_support.py` (`calendar-provider`, `document-storage`, `filing`, `jobs`, `notifications`) use the existing ten-actor sweep. Seeding is in `backend/tests/mvp_leakage_fixtures.py`; worker-produced records come from the application's own worker functions aimed at one record, on the restricted role in the PostgreSQL run. The filing and notification listings also get the page-boundary cases. Foreign mutations target state that a wrongful success would change: a pending filing, an unarchived document, an undeclared calendar and an unconsumed approval. Filing and document archive/extract are also tried by foreign holders against a shared record, with the exact status and an unchanged snapshot.

## Tasks and acceptance

1. The 13 inventory entries are classified as swept and are requested by negative actors on SQLite.
2. A control fails if any operation is again classified as an uncovered limitation.
3. The same sweeps and the added boundary scenarios run through the restricted PostgreSQL role.
4. The existing sensitivity controls stay unchanged and pass.

Not covered: timing or side channels, discovery boundary positions, the Work module (own authority suites), real providers or channels, the local-folder filing destination's request path, domain profiles and complete original/history portability.

See [tasks](tasks.md) and [convergence](convergence.md).
