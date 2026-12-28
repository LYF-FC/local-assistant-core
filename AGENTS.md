# Engineering rules

Read `.specify/memory/constitution.md` and the relevant feature contract before meaningful changes. Preserve FastAPI/PostgreSQL/React, explicit scopes, Windmill/Home Assistant boundaries and separately reviewed accelerated/native components.

Use synthetic data only. Never commit private records, credentials, `.env`, runtime exports or host-specific plans. No production access/outbound AI side effect. Use locked uv/npm dependencies and `make check`; permission/migration/audit changes need negative tests and actual disposable PostgreSQL evidence. Keep commit-before-release audit, full restoration tests, real role/idempotence checks and current identity authority.

Use specify/clarify/plan/checklist/tasks/analyze/implement/converge for meaningful work. Precedence: constitution; explicit owner-approved decisions (which must be reflected in the master); [PROJECT_MASTER.md](PROJECT_MASTER.md), the single consolidated authority for current scope, MVP gates, delivery status, priorities and sequencing; the register; `docs/MVP_ACCEPTANCE.md`; specs and feature contracts; architecture and operational procedures keep authority over their own subjects. ROADMAP, CONTEXT, CHANGELOG, BACKLOG_STATUS and similar files are sequencing views or dated history and must not carry independent current status. Rule: update the authoritative source, then regenerate derived views (`python3 scripts/build_feature_overview.py`); never hand-edit `FEATURE_OVERVIEW.md` or `FEATURE_DASHBOARD.html`. Keep implementation, integration (merged), testing, verification and acceptance as separate facts, each with evidence; unknown stays unknown, a synthetic capability is never described as a real integration, in-process tests are not restart proof, and only the owner accepts a gate (naming environment and scope). Mark merged delivery only after merge with a verified PR number and merge commit; branch engineering and host acceptance are different states. A PR that changes delivered behavior updates its gate entry in the master and any affected register row in the same PR.

Prepare coherent batches and local checks before pushing. Use the conservative CI scope policy and mandatory scope/final gate; unknown/critical changes and scheduled/manual events require full coverage. Deliberate skips are not test-pass evidence. Full exact-main evidence and separately reviewed host/recovery gates are required for production/package certification. Keep readonly tokens, SHA-pinned actions, no pull_request_target and no production secrets or database/test-result caches. Record final CI evidence in PR metadata without evidence-only source pushes. Never merge automatically.

## Working in parallel

Several agents implement different features at the same time. The owner decides who does what in the private coordination thread; the owner or the session brief gives its address.

1. **Claim before starting.** Read the thread and the open PRs. Post the feature, the branch, the exact base commit, the spec number, the migration number if there is one, and the main files. One feature has one agent. If a claim overlaps yours, stop and settle it in the thread.
2. **Numbers.** Take the next free spec and migration number, counting open PRs and claims as well as `main`. Only one unmerged migration may follow a given revision; otherwise wait or stack on that branch. A migration, grant, role or new outbound access needs the owner's approval of the design first.
3. **Own worktree.** One branch and one worktree per feature, named as in [the orchestration guide](docs/project-orchestration/README.md). Never edit another agent's branch or worktree. Give a local Compose stack its own project name and ports. Never use the family installation's folder, database, project name or ports.
4. **Check locally, then push.** Run `make check`, `uv run --locked bandit -r app ../pdf-worker -q` from `backend/`, and the PostgreSQL and container tests your change touches, as far as your machine allows. Say what you could not run.
5. **Draft PR.** Post its number, exact head, what ran, what did not, and what the reviewer should attack. A new push needs a new post.
6. **Review.** The reviewing model comes from another model family than the author. Two sessions of the same model are not independent. Answer each finding with a fixing commit or with evidence.
7. **Merging.** Never without the owner's explicit yes on that PR, given to you directly. All agents may post from the owner's account, so a comment alone is not that yes.
8. **After another PR merges,** update your branch, regenerate the register fingerprint and derived views, and run the checks again.

This repository is public: keep family, address, host and network details out of commits, PRs and issues.
