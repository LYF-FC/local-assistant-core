# Spec tooling-004 (provisional name): Gate 8 case G8-A, network loss against the real disposable app stack

Status: slice brief from A1Claude (stand-in A1), 24 December 2026, after the owner's "Gate 8: go ahead". It replaces the 19 December scope at `74df659`. Test and harness only. The spec number is provisional; A8/A6 decide it.

## Problem

Gate 8 asks for evidence that losing the external network does not stop the local household journeys. The earlier attempt was blocked because the existing isolated stack has no external route to cut. This slice does not change the stack. It adds one disposable, internal-only Docker network that holds a synthetic "external" sentinel, joins exactly one real service container (`api`) to it, and cuts and restores that one attachment while a real browser keeps using the app.

## Slice brief (what is built)

1. `scripts/gate8-egress/run.sh`: one disposable Compose project (own project name, database, loopback ports and non-overlapping subnets, with an inventory check that refuses to start if any of them is taken), a trusted per-run test CA, a synthetic seed, and always-on video and trace.
2. One Playwright case, `frontend/gate8-egress/gate8-egress.spec.ts`, run in the Node 26 browser container of the family-alpha pattern.
3. One extra Docker network created with `--internal` (no route off the host) and one sentinel container on it. Only `api` is connected to it. Every connect, disconnect and removal first checks the run label (and, for `api`, the Compose project and service labels).
4. Sequence: baseline (sentinel unreachable from `api` before it is connected); control (reachable after connect); cut with `docker network disconnect` (unreachable, by address and by name); while cut, a real UI journey (create a private task, read it, schedule a reminder, read it, reload); reconnect (reachable again); the records made during the cut exist exactly once (count in the disposable PostgreSQL); teardown removes only what this run created and checks that nothing carrying this run's labels is left.
5. Never cut: PostgreSQL, the host network or VPN. Shared Ollama is not touched (it is not part of the disposable project). No mocked frontend. No backend pytest step, so pytest-socket does not apply.

## What this case does NOT show (stated in the script output and in `convergence.md`)

- queued external work;
- pending or unavailable states for an external destination;
- exactly-once delivery after reconnect.

The application at `423f0ec` has no outbound integration besides the local model relay. Those three claims depend on Gates 5 and 7 and stay unproved. What this case does show is narrower: with one container's only "external" attachment removed and restored, the local parent-facing journey keeps working and keeps its records once.

## Clarifications

- Q: Is the sentinel an application service? A: No. It is a labelled test container (the already-built `api` image, python only, read-only, all capabilities dropped) on the internal network. It is not part of the Compose project.
- Q: Why is "unreachable" a meaningful result? A: `api` is also checked before it is connected (must be unreachable) and while connected (must be reachable). The same probe, same address and same name give a different answer only because of the attachment. The probe prints the exception class on failure, so a probe that fails for another reason is visible.
- Q: Why does the UI journey not depend on the cut? A: It does not need to; that is the claim ("local journeys do not need the external route"). The case does not claim the journey would fail without it.
- Q: Where does the stack run? A: On the host Docker engine of whoever runs `run.sh` (A5). Nothing is published except two loopback ports.
- Q: Hosted CI? A: Not switched on in `scripts/test-containers.sh`; see "Hosted CI" below.

## Hosted CI

The case drives the Docker CLI (create, connect, disconnect, remove networks and containers) from the host while a browser container runs. `scripts/test-containers.sh` runs one shared stack named `local-assistant-core-dev` in `BUTLER_ENV=test` and uses `scripts/test-ci-browser.sh`, which needs a runner-installed CA and refuses anything else. The family-alpha harness this one is modelled on is likewise not a hosted-CI step. So this test is **not** switched on in `scripts/test-containers.sh`; it is run by `bash scripts/gate8-egress/run.sh`. A hosted job for it would be a separate decision (owner/A1) and is listed as open.

## Migrations, grants, product code

None. No migration, database grant, configuration validator or product code is changed. (If a later slice needs any of these, they are the owner's decision and await owner approval.)

## Open questions (not answered by the owner)

1. Is a hosted-CI job for this case wanted, given it needs Docker CLI control from a runner step? (Currently: run by A5 on the Mini only.)
2. Is the disposable stack `BUTLER_ENV=development` acceptable as the Gate 8 environment, or must it run as `family_alpha`? (This slice uses development; the family-alpha pieces such as the filing folder are not needed for a task/reminder journey.)
3. Does Gate 8 want the three "not shown" claims proved by a later case once Gates 5 and 7 exist? (Out of this slice.)
4. The spec number is provisional.

## Acceptance (for A5's run, not claimed here)

`run.sh` exits 0 only if: preflight passed; baseline unreachable; control reachable; cut verified by inspect and by probes; the Playwright case passed once with 0 skipped / 0 flaky and has a video and a trace; reconnect reachable; exactly one task and one reminder exist for this run; and teardown left no container, network or volume with this run's labels or project.
