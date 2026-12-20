# Convergence: spec 119

Base and head at the time of writing: `13d61ad6e8c16aa70f6878c9812a1470613628a0` plus this documentation commit.

## What is implemented

**Nothing.** No application, migration, test, frontend or workflow file changed. This folder holds the contract, plan and task list only.

## Why it stopped

The slice brief says to prefer no schema change and to stop and document if a migration is necessary. It is: the PostgreSQL trigger `butler_seal_filing()` (migrations 0034 and 0039) refuses every `filing_executions` INSERT that has no approved, reviewed invoice plan, and a copy-restricted PDF can never have one (`invoice_review.eligible` requires extraction status `ready`). Creating a review row for it would be false data and would unlock invoice review. The proposed migration, its downgrade rule, the alternatives and the evidence it needs are in `spec.md`, "Database change". It awaits owner approval; migrations and grants are the owner's decision.

## Checks of the documents against each other

Read through once by the author: `spec.md` behaviour, `plan.md` steps and `tasks.md` items name the same route, purpose, path, checks, files and stop condition; every unanswered question is listed as open in `spec.md`. No tool checked this.

## Tests

No test was written for this slice. `make policy` (repository checks and script tests) was run twice on the tree with these documents and printed no make error (the second run was filtered for errors only; its exit code was not captured separately). The full `make check` (backend ruff and pytest, frontend tests and build) was **not run**: no code changed, so it would say nothing about this slice. No vitest, browser or PostgreSQL test exists or ran; browser and PostgreSQL tests do not run in this worktree in any case.

## Remains

Everything in `tasks.md` from T4. In order: the owner's migration decision; the implementation and its in-process, frontend and mocked-browser tests; PostgreSQL negative and trigger evidence on a disposable database; A5's recorded Mini browser case with a synthetic copy-restricted PDF; A4's review of the exact head; the A6 gate, register and derived-view update. Then, separately, A1's private owner-authorized walkthrough. Owner acceptance remains separate and is not claimed here. Nothing is marked merged, accepted or deployed.
