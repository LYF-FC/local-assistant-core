# Tasks: tooling-004 Gate 8 case G8-A

`[x]` means the work was done; `[ ]` means it was not. Test levels are in `convergence.md`.

- [x] T1 Read AGENTS.md, SPEC_KIT.md, the family-alpha harness, the compose files, the task and reminder browser specs.
- [x] T2 spec.md (with clarifications and open questions), plan.md, tasks.md written before the code.
- [x] T3 `scripts/gate8-egress/check_stack.py`, `network.override.yml`, `seed.py`, `verify_report.py`.
- [x] T4 `scripts/gate8-egress/run.sh`.
- [x] T5 `frontend/gate8-egress/playwright.config.ts` and `gate8-egress.spec.ts`.
- [x] T6 Static checks that could run: Python parse, `check_stack.py` config judgement run, `make policy` (pass). `make check` as a whole did **not** finish green here (backend environment failures; frontend dependencies absent). **`bash -n` not run** (no approval available).
- [x] T7 `convergence.md`.
- [ ] T8 A5 run of `bash scripts/gate8-egress/run.sh` on a host with Docker (not possible here).
- [ ] T9 Hosted-CI decision (open question 1). Not switched on in `scripts/test-containers.sh`.
- [ ] T10 A6 records; A8 number; owner acceptance of Gate 8 (separate).
