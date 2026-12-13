# Plan

## Design

- `frontend/recording.config.ts` exports `recording(configName)` returning `outputDir`, `reporter` (line + json) and `use` (trace/video on, screenshot off, viewport).
  The run folder comes from `BUTLER_RECORDING_RUN_DIR` (set by the shell entry points, by the workflow through the GitHub variables, or computed once and
  written back to the environment so Playwright workers agree). Each invocation writes `invocation.json` (config, lane, spec, gate, viewport).
- `scripts/recording.py` (standard library): folder layout (`begin`), Docker mount arguments, index builder (reads `report.json`, `invocation.json`,
  `manual.json`, `run.json`), receipts (`annotate`), root `INDEX.md`, and `pack` (manifest with run id, attempt, SHA and a SHA-256 per file, then tar).
- `scripts/recording-env.sh` is sourced by `test-containers.sh`, `test-ci-browser.sh`, `test-local-browser.sh`, `record-manual.sh`; nested scripts reuse one run folder.
  The index is built in the existing exit traps with `|| true`, so exit statuses do not change.
- CI: `containers` job gets `BUTLER_RECORDING_SHA` (PR head SHA), a lane label on the mocked step, the self-test spec in the mocked step, then pack, `age`
  encrypt and upload (`retention-days: 1`) guarded by the repository variable. Workflow permissions stay `contents: read`; actions stay SHA-pinned.
- Delivery: listener (loopback, HMAC check, fsynced spool, blocking queue, startup replay) calls `recording_delivery.deliver`: lock, marker check, GitHub run
  check, artifact lookup by exact name, download, safe unzip, `age -d` (identity must be owner-only and outside the repo), safe untar, manifest and checksum
  verification, one rename into `github-ci/<sha>/<run>-<attempt>/`, marker, optional remote deletion.
- Relay (R5a): `scripts/recording_event_relay.py` spawns the configured PR-scoped `gh event listen` command, blocks on its output, and on startup and each trigger
  runs `authenticated_runs` (PR head, `ci.yml` runs for the SHA, exact attempt, all must agree, completed only) then `recording_delivery.deliver` with that
  description. It does not touch the validation logic of `recording_delivery.py`. End of stream returns 75 for the supervisor to restart.
- Manual: `frontend/tools/manual-capture.mjs` (headed, new context, `recordVideo`, `tracing`), started by `scripts/record-manual.sh`.

## Decisions

- Folder `tooling-001-…` instead of a number (collision with specs 107 and 108 on other branches).
- `age` encryption with the recipient as a repository variable; no secret in the workflow or the repo.
- Python scripts follow the repository's existing offline-script style; tests are `scripts/test_recording.py`, added to `make policy` and the CI `scope` job.

- The relay is the only PR path; the webhook listener stays in the tree as the not-enabled inbound alternative rather than being deleted, so the owner's decision stays open.
- Tests: `scripts/test_recording.py` gains a `Relay` class (`gh` stand-in answering pull, run list and attempt calls) in the same file already wired into `make policy` and the CI `scope` job.

## Risks

- `gh event listen` flags and output shape unverified here (spec C9); the relay does not depend on the payload for identity.

- Playwright and Docker lanes cannot run in this environment; real recording, real GitHub download and real `age` encryption are unproven here.
- The Mini's existing `validate_spec107_browser.sh` rewrites a literal `video: "off"` in the candidate config; the new config has none, so that harness needs the
  recorder applied instead (A5 task).
