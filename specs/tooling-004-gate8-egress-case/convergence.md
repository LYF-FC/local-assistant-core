# Convergence: tooling-004 Gate 8 case G8-A

Base `423f0ec`, branch `codex/gate8-egress`. Test and harness only: no product code, configuration validator, migration or database grant is changed (none is proposed; any later need would be the owner's decision and would await owner approval).

## Implemented

- `scripts/gate8-egress/run.sh`: disposable Compose project `local-assistant-core-g8-egress` (database `butler_g8`, loopback ports 29805/29808, subnets `172.29.250.0/26` plus `172.29.250.64/28`), inventory and rendered-config preflight, trusted per-run CA, synthetic owner, always-on video and trace, the label-checked network cut, independent PostgreSQL counts, and label-verified teardown.
- One `--internal` Docker network with one synthetic sentinel container; exactly one service container (`api`) is connected to it. The four Docker mutations (connect, disconnect, remove sentinel, remove network) go through wrappers that read labels first and refuse on a mismatch; each action is logged to `gate8-actions.log`.
- Sequence in the script: baseline (unreachable, not attached) → connect → control (reachable by address and by name; the network holds exactly api and the sentinel) → cut with `docker network disconnect` (api no longer attached; the sentinel is shown still alive; unreachable by address and by name; the app itself still healthy) → real-browser journey while cut (create a private task, read it, schedule a private reminder, read it, reload, read both again) → still unreachable → reconnect → reachable again → browser reload → PostgreSQL counts exactly one task and one reminder.
- `frontend/gate8-egress/` Playwright config and the one case, in the Node 26 browser container (image from the family-alpha Dockerfile, own tag), taking turns with the shell through marker files.
- `check_stack.py`, `seed.py`, `verify_report.py`, `network.override.yml` as support.

The one command A5 runs (from a clean checkout of the head to be tested, on a host with Docker and Compose >= 2.24):

```
bash scripts/gate8-egress/run.sh --expect-head <full or short sha>
```

## What this case does NOT show

- queued external work;
- pending or unavailable states for an external destination;
- exactly-once delivery after reconnect.

The app at `423f0ec` has no outbound integration besides the local model relay; those three depend on Gates 5 and 7. The script prints this at start and at end. The case shows only that, with the one container's attachment to an internal "external" network removed and restored, the local task and reminder journey keeps working through the real UI, survives reloads, and leaves each record exactly once.

## What was tested, at which level

| Level | Result |
| --- | --- |
| `check_stack.py` `config` judgement, run in-process on a synthetic rendered config | Ran: accepts the good config, refuses a config with a public port, host networking and a postgres on a second network. The `inventory` function was not run. |
| Python syntax of the four Python files (parsed with `ast`) | Ran: pass. |
| `make policy` (repository checks, CI-scope tests, readiness, recording tests) | Ran: pass with the new files present. |
| `make backend` | Ran as part of `make check`: **fails in this macOS environment** (51 failed, 652 errors, mostly recovery-staging and environment tests; the same class of failure spec 120 recorded in this environment). No backend file is changed by this slice, so the failures are not caused by it, but `make check` as a whole did **not** finish green here. |
| `make frontend` | **Not run**: `node_modules` is absent here (`vitest` and `tsc` not found) and installing dependencies was not done. The new spec and config are not under any `tsconfig` include (as for `frontend/family-alpha`), so `tsc` would not check them either; they are **not type-checked or linted**. |
| `bash -n scripts/gate8-egress/run.sh` | **Not run**: the command needed an approval that was not available in this session. The script has therefore had no syntax check, no `shellcheck`, and was never executed. |
| Docker: network create, connect, disconnect, probes, teardown | **Not run** (no Docker use here). |
| Browser (Playwright, video, trace) | **Not run.** Selectors and button names were copied from `frontend/e2e/tasks.spec.ts` and `reminders.spec.ts`, not exercised. |
| PostgreSQL counts | **Not run.** |

## Fix after the first run (t_7fc1c3fe at `3ffc75a`, task t_c61b7d1e)

A5's run exited 1: the network was cut, one task and one reminder were created, then the shell waited 240 s for `journey-done`. The trace shows the last browser action: after the reminder was saved, `openReminder` opened "My reminders", chose the access scope, then called `click()` on the task-title button. That locator never resolved. Cause: the reminder inbox opens on the state filter "Delivered"; a freshly scheduled reminder is listed only under "Scheduled" (`frontend/src/RemindersPanel.tsx`; `frontend/e2e/reminders.spec.ts` selects it first). So this was a **test selector defect, not a product defect and not an effect of the cut**; the task and reminder were written correctly (`evidence.json` has the task id; A5's counts were 1 and 1). `click()` has no action timeout, so it waited until the shell gave up.

Change (test only, `frontend/gate8-egress/gate8-egress.spec.ts`, `openReminder`): select "Reminder state" = "Scheduled", then `expect(row).toBeEnabled()` (30 s expect timeout) before the click, so a missing row now fails in 30 s with `abort-from-test` instead of hanging. The 240 s wait in `run.sh` is unchanged and no check was weakened. The same helper runs after reconnect, so that step is fixed too.

Not run: browser, Docker and PostgreSQL levels. The fix is derived from the trace and the product source and has not been exercised; the next A5 run must confirm it.

## Hosted CI

**Not switched on in `scripts/test-containers.sh`.** The case needs the host Docker CLI to cut and restore a network while a browser container runs; the shared CI stack, its fixed project name, `BUTLER_ENV=test` and `scripts/test-ci-browser.sh` do not offer that, and the family-alpha harness it follows is also outside hosted CI. Hosted CI therefore does not run this case. A skipped or absent test looks green; this one is simply absent from CI by design until the owner or A1 decides otherwise.

## What remains

- A5: run the command above on a Docker host and report the output, `probes.txt`, `db-counts.txt`, `gate8-actions.log`, the report, video and trace. Until then nothing about the real network cut is proved; the first run may expose script or selector mistakes.
- Things to check in that first run (not claimed): that `--ip` on the internal network and the network alias work on the host's Docker; that an api container probe to a detached internal-network address fails rather than hangs past 3 s; the exact text of the scheduled-reminder article (`/scheduled/i`).
- Open questions in `spec.md` (hosted CI; `development` vs `family_alpha` environment; later cases for the three unproved claims; the spec number).
- A6 updates the status records. Owner acceptance of Gate 8 is separate and not implied.
