# Convergence

Slice brief t_9c961fa3 (coordination gate t_ff8322f6), branch `codex/muse-tooling-recording`, base `main` at `aff0535`. Status records
(PROJECT_MASTER, feature register and generated views, ROADMAP) are updated in the A6 step.

## Implemented (in the worktree, committed on the branch; not pushed, no PR)

R1–R8 of `spec.md` as listed in `tasks.md` T1–T9, plus R5a (T11–T13), added by card t_f83e2723 on top of head `13a1b35`: `scripts/recording_event_relay.py` connects pull-request delivery to an outbound, PR-scoped `gh event listen` stream instead of an inbound webhook. `recording_delivery.py` and `recording_listener.py` are unchanged. Folder name decision: `tooling-001-browser-recordings` because specs 107 and 108 already exist on
other branches (`codex/muse-spec107-durable`, `codex/muse-spec108-durable`).

## Tested, and at which level

| Check | Level | Result |
|---|---|---|
| `python3 -B scripts/test_recording.py` (16 tests: the 11 above plus 5 `Relay` tests) | Unit, offline, `gh` and `age` replaced by stand-ins | Pass. Covers folder layout and mode 700, index links/outcomes/receipts, delivery idempotence and replay (second call makes no GitHub call), wrong SHA / attempt / repository / event refused, tampered content and `../` archive member refused, identity mode check, no-artifact marker, optional remote deletion, webhook signature, spool dedupe |
| `make frontend` (npm ci, vitest, `tsc -b && vite build`) | Repository check | Pass. `tsc -b` does not include the Playwright configs or `recording.config.ts` |
| `make policy` (includes workflow checks in `check_repository.py`: SHA-pinned actions, read-only token) | Repository check | Pass |
| `make backend` | Repository check | **Fails: 51 failed, 652 errors, 3032 passed** (recovery-set and calendar-fetch tests, e.g. `test_recovery_set_publish.py`). I changed no backend file; I did not check the same tests on `main` here. Earlier slices (spec 106 `tasks.md`) record the same backend step failing on this host |
| Playwright with the new configs (both lanes), real video/trace files, `show-trace` | Browser | **Not run here** (approval to run Playwright was not available, and browser tests do not run in this environment) |
| Docker real-stack lane, `scripts/test-containers.sh`, hosted CI | Container / hosted | **Not run** |
| PostgreSQL tests | Database | **Not run**; nothing here touches the database |
| Relay (`Relay` tests) | Unit, offline, `gh` and `age` stand-ins | Pass. Startup read delivers; later events (typed, unparseable) are duplicates with no second download; a forged run/attempt/SHA in the event payload is never used; another workflow, an unfinished run and a pull request of another repository are not delivered; an attempt lookup that disagrees with the PR head is refused and logged; a command without `{pr}` or with a non-numeric PR is refused |
| `make policy` after the relay (repository policy, CI scope tests, `test_recording.py`) | Repository check | Pass |
| `make check` after the relay | Repository check | Stops at the backend step with the same recovery-set and calendar-fetch failures as before (e.g. `tests/recovery_set_support.py` `build_world` returns `internal_error`); I changed no backend file and did not check `main` here. Make halts there, so `make frontend` was not re-run after this change (it was run before; this change touches no frontend file) |
| Real `gh event listen` stream, flags and output shape, reconnect after the 24 hour expiry, relay under a LaunchAgent | Integration | **Not run**: `gh` could not be run in this session. The command is configurable and the payload is not trusted (spec C9) |
| Real GitHub download, real `age` encryption/decryption, webhook delivery, listener restart | Integration | **Not run** (needs the owner steps below) |
| `scripts/record-manual.sh` / `manual-capture.mjs` (headed browser) | Manual | **Not run** |
| Shell scripts (`recording-env.sh`, `test-local-browser.sh`, edits to `test-ci-browser.sh` / `test-containers.sh`) | — | Not executed; only read back. `bash -n` was not run |

New browser tests: `recording-selftest.spec.ts` is named in the CI step that runs the mocked lane (`ci.yml`, "Synthetic document and invoice browser regressions"),
so hosted CI runs it. `recording-selftest-fail.spec.ts` fails on purpose, is skipped unless `BUTLER_RECORDING_SELFTEST=fail`, and is deliberately not in CI.
Neither is in `scripts/test-containers.sh`, because they use the mocked config, not the real stack.

## Conflicts between the brief and repository reality (recorded, nothing weakened)

1. **Read-only GitHub access vs. removing the remote artifact.** Deleting an artifact needs Actions write access. The delivery script deletes only when
   `BUTLER_RECORDING_DELETE_TOKEN` is set on the Mini; otherwise `retention-days: 1` removes it and the marker says `remote_removed: false`.
2. **Event-driven with no polling vs. a Mac behind NAT.** GitHub can only push to a reachable URL. For pull requests the outbound relay (R5a) removes that need; for other event types the inbound listener still needs an exposed URL (owner's choice, open).
3. **"Every workflow that runs synthetic browser tests".** Only `ci.yml` job `containers` runs any; `release-candidate.yml` has none.
4. **Pull requests from forks** receive no repository variables, so they upload no encrypted artifact (skipped by condition, visible in the run).
5. **The Mini's `validate_spec107_browser.sh`** rewrites a literal `video: "off"` in the candidate config and exits when it finds none; the new config has no such literal,
   so on candidates that carry this change that harness must apply the recorder instead (A5 task), not the regex.

## Owner steps (nothing was created or stored by this slice)

1. On the Mini: `brew install age`; `install -d -m 700 ~/.config/butler-recordings`; `age-keygen -pq=false -o ~/.config/butler-recordings/age.key` with age v1.3 or later; `chmod 600` the file.
   Note the printed public key (`age1…`). The private key never leaves the Mini.
2. GitHub repository variable (not secret) `BUTLER_RECORDING_AGE_RECIPIENT` = that public key. Until it exists the workflow uploads nothing.
3. A read-only GitHub login on the Mini that can read Actions artifacts (`gh auth status`). Optional `BUTLER_RECORDING_DELETE_TOKEN` (Actions write) for remote removal.
4. Pull requests: set `BUTLER_RECORDING_EVENT_COMMAND` (the installed `gh event listen` command for one pull request, with `{pr}`) and run
   `python3 scripts/recording_event_relay.py --pr <number>` under a user LaunchAgent (`KeepAlive`), environment in `docs/BROWSER_RECORDINGS.md`. No webhook, secret or tunnel.
5. Only if the owner chooses the inbound alternative (see below): a repository webhook ("Workflow runs", JSON, secret in an owner-only file) and a reachable URL.

## Transport alternatives (recorded, nothing decided or enabled)

| Alternative | Covers | State |
|---|---|---|
| Outbound PR-scoped `gh event listen` relay (R5a, this change) | Pull requests only, one relay per followed PR | Implemented, offline-tested only; real stream unproven here |
| Inbound `workflow_run` webhook + public tunnel/relay (`recording_listener.py`) | All event types | Code at head, not enabled. **OPEN, owner decision**: whether to expose a URL, which tunnel |
| Repository-wide `gh event` subscription | All event types | Not available to this account (per the slice brief); not used. OPEN if that changes |
| Scheduled / manual delivery run | Push to `main`, scheduled, manual | Not built. **OPEN, owner decision** (a scheduled job would be polling-like and conflicts with "no polling" unless the owner accepts it) |

Automatic push/main, scheduled and manual CI delivery lanes remain **OPEN** and are not claimed done.

## What remains

- Delivery of push-to-`main`, scheduled and manual runs (the OPEN lanes above).
- First real run of the relay: confirm the `gh event listen` flags and output shape, the `ci.yml` run `path` value the relay filters on, and a restart after the stream ends.

- A5 proof of video and trace for one passing and one failing test, both lanes (commands below).
- First hosted CI run with the variable set, then the end-to-end delivery check (the owner steps above).
- Open questions in `spec.md` (delivery for non-PR events, deletion token, whether a packing failure should fail CI, viewport wording).
- Unmeasured: extra time and disk from recording in the 25-minute `containers` job.

## Findings recorded, not fixed

- The backend step failure above (not caused by this slice, not verified on `main` here).
- `frontend/tsconfig` does not type-check `playwright*.config.ts` or `recording.config.ts`.
- Old `frontend/test-results/meeting-local` output dir of the mocked lane is replaced by the recording folder; screenshots that specs write to `test-results/*.png` are unchanged.

## Commands for A5 (card t_ea949eed)

Index and paths: run folder `~/Movies/Butler Playwright/local/<sha>/<UTC>-<lane>-<pid>/` (or `github-ci/<sha>/<run>-<attempt>/`), with `index.md`, `index.json`;
all runs listed in `~/Movies/Butler Playwright/INDEX.md`. Videos and traces: `<run>/<UTC>-<config>-<pid>/test-results/<test>/video.webm` and `trace.zip`.
Open a trace: `npx playwright show-trace <trace.zip>` from `frontend/` after `npm ci --ignore-scripts`.

(a) Local real-stack lane (Linux Chromium in Docker, as in `validate_spec107_browser.sh`; `test-ci-browser.sh` only runs when `GITHUB_ACTIONS=true` and `RUNNER_OS=Linux`):

```
eval "$(BUTLER_RECORDING_SHA=$(git rev-parse HEAD) python3 scripts/recording.py begin --lane real-stack --spec <N> --gate "<gate>")"
REC=(); while IFS= read -r line; do REC+=("$line"); done < <(python3 scripts/recording.py docker-args)
docker run --rm --network "container:$caddy" --shm-size 1g --mount "type=bind,src=$scratch,dst=/work" "${REC[@]}" --workdir /work \
  -e GITHUB_ACTIONS=true -e RUNNER_OS=Linux -e BUTLER_ENV=test -e BUTLER_BROWSER_TESTS=1 -e BUTLER_E2E_ORIGIN=… -e BUTLER_CI_CA_FILE=/work/root.crt \
  --entrypoint /bin/bash "$image" -lc 'cd frontend && npm ci --ignore-scripts && cd .. && bash scripts/test-ci-browser.sh <spec file> [--grep …]'
python3 scripts/recording.py index "$BUTLER_RECORDING_RUN_DIR"
```

Do not pass `--trace` or `--output`. The scratch copy must contain this slice's `frontend/recording.config.ts`, both configs and the scripts. Output: `$BUTLER_RECORDING_RUN_DIR`.

(b) Local mocked lane (after `cd frontend && npm ci --ignore-scripts && npx playwright install chromium`):

```
BUTLER_RECORDING_SPEC=<N> BUTLER_RECORDING_GATE="<gate>" bash scripts/test-local-browser.sh recording-selftest.spec.ts
BUTLER_RECORDING_SELFTEST=fail bash scripts/test-local-browser.sh recording-selftest-fail.spec.ts    # expected exit status 1
```

Each prints `Browser recordings: <run folder> (index.md)`. Pass case: outcome `passed`, video and trace links; fail case: outcome `failed` with an error line, video and trace links.

(c) CI delivery verification: offline logic `python3 -B scripts/test_recording.py`. Real path after the owner steps: push a branch (A1's decision), wait for the run, then check
`~/Movies/Butler Playwright/github-ci/<head sha>/<run>-<attempt>/index.md`, `~/Movies/Butler Playwright/github-ci/.delivered/<run>-<attempt>.json`, and that the artifact
`butler-recordings-<run>-<attempt>-<sha>-containers` holds only a `.tar.age` file. Replay (must print `already-delivered`):
`python3 scripts/recording_delivery.py --repository OWNER/NAME --event-file <saved workflow_run payload>`. Restart test: kill the listener after the 202 and start it again;
the spool file under `github-ci/.spool` is processed once.

(d) Manual capture: `bash scripts/record-manual.sh --url http://127.0.0.1:<port>/ --label <name> --spec <N> --gate "<gate>"`, then close the window. Output
`<run folder>/<UTC>-manual-<name>/video/*.webm` and `trace.zip`; listed in `index.md` as a manual session.

(e) Index: `<run folder>/index.md` and `index.json`; root `~/Movies/Butler Playwright/INDEX.md`. Receipts: `python3 scripts/recording.py annotate "<run folder>" --receipt label=file …`.
