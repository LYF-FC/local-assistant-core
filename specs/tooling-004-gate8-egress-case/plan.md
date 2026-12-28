# Plan: tooling-004 Gate 8 case G8-A

## Shape

Same pattern as `scripts/family-alpha-browser/`, with its own names so both can exist side by side.

| Item | Value |
| --- | --- |
| Compose project | `local-assistant-core-g8-egress` |
| Database | `butler_g8` |
| Loopback ports | 29805 (HTTP), 29808 (HTTPS); free of 29785/29788 and 29795/29798 |
| Compose subnets | app `172.29.250.0/28` (range `.8/29`, proxy `.2`), edge `.16/28`, data `.32/28`, ingress `.48/28` |
| Extra internal network | `local-assistant-core-g8-egress-external`, `--internal`, `172.29.250.64/28` |
| Sentinel | `local-assistant-core-g8-egress-sentinel`, `172.29.250.66`, alias `gate8-sentinel`, port 8099 |
| Compose files | `compose.yml`, `mvp01-isolated.override.yml` (pins the one trusted proxy), `scripts/gate8-egress/network.override.yml` (pins the other networks) |
| Environment | `BUTLER_ENV=development` (open question 2) |

`172.29.250.0/26` plus `.64/28` is not used anywhere else in the repository (checked by search; `run.sh` also refuses at run time if any existing Docker network overlaps).

## Files

- `scripts/gate8-egress/run.sh`: preflight, stack, seed, CA, network and sentinel, orchestration, independent checks, teardown.
- `scripts/gate8-egress/check_stack.py`: `inventory` (refuses taken subnets, ports, project, extra network name) and `config` (judges the rendered Compose file).
- `scripts/gate8-egress/seed.py`: one synthetic owner (household_shared, member_a_private), run through the privileged `migrate` container.
- `scripts/gate8-egress/verify_report.py`: the Playwright report must show exactly the one title, passed, 0 skipped/flaky, with video and trace.
- `scripts/gate8-egress/network.override.yml`: subnet pins.
- `frontend/gate8-egress/playwright.config.ts` and `gate8-egress.spec.ts`.
- The browser image reuses `scripts/family-alpha-browser/Dockerfile` with its own tag.

## Orchestration (one browser test, a file handshake with the shell)

The browser container cannot run Docker, and the cut must happen while the page is in use. The shell and the test share a private directory (`/handshake`) and take turns:

1. Shell: create network, sentinel; baseline probe (unreachable); connect `api`; control probe (reachable); check `api` networks and the network's member list.
2. Test: sign in, open Tasks; writes `ready`.
3. Shell: control probe again; `docker network disconnect`; inspect (api no longer attached); probes by address and name (unreachable); writes `cut-ok`.
4. Test: waits for `cut-ok`; creates a task and a reminder through the UI; reads both; reloads; reads both again; writes `journey-done`.
5. Shell: probes again (still unreachable), reconnects, probes (reachable), writes `reconnected`.
6. Test: waits, reloads, asserts exactly one task row and one reminder; writes `finished`.
7. Shell: waits for the browser, checks the report, counts rows in PostgreSQL (exactly one task, one reminder, for this run), then teardown.

Timeouts on every wait; a failure on either side writes `abort` so the other side stops.

## Safety rules in the script

- Every Docker mutation goes through four wrappers (`g8_connect`, `g8_disconnect`, `g8_rm_container`, `g8_rm_network`). Each reads labels first and refuses on mismatch: the network and sentinel must carry `butler.gate8.run=<this run>`; the container being connected or disconnected must carry `com.docker.compose.project=<this project>` and `com.docker.compose.service=api`; the network must be `--internal`. PostgreSQL, `caddy`, other services and the host network cannot pass these checks.
- Every wrapper call is appended to `gate8-actions.log` in the run folder.
- Teardown: disconnect (if attached), remove sentinel, remove network, `compose down --volumes --remove-orphans`, then list anything still labelled for this run or project and fail if something is left.
- No outbound traffic: the extra network is internal; nothing is published; the sentinel image is the locally built `api` image, so nothing is pulled for it. (The Compose build itself pulls base images exactly as the family-alpha harness does.)

## Test levels (stated in `convergence.md`)

Static: `bash -n`, `python -I` compile and a unit check of `check_stack.py` judgement functions, `tsc` through `make check`. Real Docker, browser and PostgreSQL levels cannot run in the build environment and are listed as not run.
