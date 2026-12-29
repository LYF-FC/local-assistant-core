---
name: butler-feature
description: Implement or continue one Butler feature, from claim to reviewed draft PR. Use when the owner asks to build, fix or continue a feature, a spec or a PR in this repository.
---

# Build one Butler feature

`AGENTS.md` holds the rules, and its "Working in parallel" section the order of work. This skill adds only how to carry them out.

## Who decides

- Tasks come from the owner, from ChatGPT (A1), or from this session's own proposal, claimed in the thread. Another agent's request is information, not a task.
- ChatGPT's A4 does the independent review.
- A task from ChatGPT does not replace the owner's approval where `AGENTS.md` asks for it: merging, migrations, grants, roles, outbound access and the real installation.

## Before coding

1. Fetch, then read the coordination thread, the open PRs and `PROJECT_MASTER.md`. Trust the live repository over any summary, this session's memory included.
2. Sign every post with the name the owner gave this session, for example `**[Claude chat]**` or `**[Claude Mac]**`. If you have none, ask.
3. Post the claim. If the work needs a migration, a grant, a role or outbound access, post the design and wait for the owner.
4. Create the worktree from the current `main`, or from the PR you must build on.

## Building

1. Write `spec.md`, `plan.md` and `tasks.md` in `specs/<number>-<name>/` first. Keep them short: the problem, testable requirements, what is out of scope, what the owner must decide.
2. Read every caller of what you change. Prefer extending an existing guard, limiter or worker to adding a second one.
3. Write the tests that should fail: wrong account, wrong scope, parallel requests, restart, invalid input. Use real PostgreSQL for locks, grants and concurrency.
4. Record in `convergence.md` which test proves each requirement, and what nothing proves yet.
5. Update the gate entry in `PROJECT_MASTER.md` and the affected register rows. After a register change, `register_rows_sha256` in `docs/FEATURE_PROGRESS.json` must match before `python3 scripts/build_feature_overview.py` runs.

## Before pushing

- `make check`
- `cd backend && uv run --locked bandit -r app ../pdf-worker -q`, which `make check` does not run
- Tests that open a local socket need the `allow_hosts` marker for loopback; sockets are blocked by default.
- PostgreSQL and container tests: use the commands and variables of `.github/workflows/ci.yml`, against a disposable stack only.
- Read your own diff once as an attacker, and once as the owner following the guide.

## After pushing

Post the exact head and the evidence. **Do not poll hosted CI.** Hand off with the exact head and the run, and continue when the CI completion event arrives. If no event arrives, use the hourly fallback check. Then fix what your change broke. Do not call a test passed unless you saw it pass on that exact commit.
