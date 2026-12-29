# Convergence: spec 135

| Requirement | Evidence |
|---|---|
| R1 to R4, R6 | `frontend/src/care-summary.test.ts` |
| R1, R8 | `frontend/e2e/care-journal.spec.ts` (phone width, named image) |
| R5, R7 | `CareDaySummary.tsx`, to be read by the reviewer; no test proves R7 |

The calculation tests also ran on the author's machine outside vitest. No gate is accepted.
