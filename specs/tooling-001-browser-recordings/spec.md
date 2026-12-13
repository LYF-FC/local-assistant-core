# Tooling 001 — Browser recordings (video + trace) for every synthetic browser run

Tooling batch, not a product feature. Source: the slice brief (task t_9c961fa3, coordination gate t_ff8322f6), released
under the owner's standing delegation; this text does not treat that as owner acceptance of the slice. Based on `main`
at `aff0535` (PR #141 merged). Synthetic data only. This text is not a review verdict or acceptance.

Folder name: the next free number would be 107, but branches `codex/muse-spec107-durable` and `codex/muse-spec108-durable`
already carry specs 107 and 108, so this folder uses the `tooling-001-` prefix to avoid a collision.

## User story

The owner can watch a video and open an interactive Playwright trace for every synthetic browser test that ran, passing or
failing, locally and in GitHub CI, from one private folder on the Mini, with a small index that says which commit, run and
scenario each recording belongs to.

## Requirements

- R1. One shared configuration (`frontend/recording.config.ts`) is used by both `frontend/playwright.config.ts` (real stack) and
  `frontend/playwright.local.config.ts` (mocked/component). Video `on` and trace `on` for all tests, including passing ones. Tests that never open a page produce a trace alone.
  Screenshot setting, `ignoreHTTPSErrors: false`, workers, retries, timeouts, test selection and exit status are unchanged.
- R2. Output goes to `BUTLER_RECORDINGS_DIR` (default `~/Movies/Butler Playwright`), created mode 700, never inside the repository.
  One run folder per run and exact commit (`local/<sha>/<UTC>-<lane>-<pid>/`, `github-ci/<sha>/<run>-<attempt>/`) and one sub-folder
  per Playwright invocation (Playwright empties its output folder at start). Failures are recorded like successes.
- R3. `scripts/test-containers.sh`, `scripts/test-ci-browser.sh` and a new `scripts/test-local-browser.sh` create or reuse the run folder,
  keep their test selection and exit status, and build the index at the end. A Docker run mounts the run folder at `/recordings`
  (`scripts/recording.py docker-args`).
- R4. Every CI workflow that runs synthetic browser tests (only the `containers` job of `ci.yml`; `release-candidate.yml` runs none) records them.
  The existing screenshot upload stays. Raw recordings are never uploaded: the job uploads only an age-encrypted archive with a one-day retention,
  and only when the repository variable `BUTLER_RECORDING_AGE_RECIPIENT` (a public key) exists.
- R5. Event-driven delivery (`scripts/recording_delivery.py`, triggered by R5a for pull requests or by the not-enabled `scripts/recording_listener.py` webhook for any
  event type); no polling. Idempotent, safe across a listener restart (spool plus marker). Run id, attempt
  and exact SHA are checked against GitHub and the manifest and kept in the destination path. Download uses the existing read-only GitHub access.
  The private key exists only on the Mini. The remote artifact is removed after pickup when a deletion token is available (see C3).
- R5a. Pull-request delivery without a public endpoint (`scripts/recording_event_relay.py --pr <number>`): one outbound `gh event listen` stream scoped to
  that one pull request (`com.github.pull_request.check_suite.status.changed.v1`) is the trigger. No tunnel, no inbound listener, no repository-wide
  subscription, no polling, no new LaunchAgent (the relay takes the slot the listener would have used). At startup and on each trigger the relay reads the
  pull request head SHA, the `ci.yml` runs for that SHA and the exact run attempt through the authenticated `gh api`, refuses when those disagree or the
  repository differs, skips runs that are not completed, and calls `recording_delivery.deliver` unchanged (artifact name, manifest, checksums, `.delivered`
  marker). Run, attempt and SHA never come from the event payload. When the stream ends (disconnect, 24 hour expiry) the relay exits with status 75 and
  the supervisor restarts it, which reconciles once more. Pushes to `main`, scheduled and manual runs are not covered by R5a.
- R6. One documented manual capture command (`scripts/record-manual.sh`): headed Chromium, fresh context (no personal profile), loopback hosts only
  unless a host is explicitly allowed, video + trace into the same root, index updated. Nothing is recorded without running it.
- R7. A small index per run (`index.json`, `index.md`) and a root `INDEX.md`: spec and gate when given, exact SHA, run and attempt, browser and viewport,
  synthetic environment, scenario, outcome, relative video and trace links, named steps, skipped prerequisites, remaining checks; non-UI receipts are
  copied in and linked with their SHA-256, and the index labels the browser segment's limits.
- R8. A self-test: `browser/recording-selftest.spec.ts` (passes; runs in CI so a missing recording shows up) and
  `browser/recording-selftest-fail.spec.ts` (a deliberate failure, skipped unless `BUTLER_RECORDING_SELFTEST=fail`, never named in CI).

## Clarifications

- C1. Why `age` and not GitHub's own artifact protection: an artifact in a public repository is downloadable by anyone, so only the encrypted file is uploaded.
  The decryption material (age private key) is created on the Mini and never leaves it; the workflow holds only the public key, stored as a repository *variable*.
- C2. The `containers` job runs both the mocked local lane and the real-stack lane, so one transfer artifact per run holds both.
- C3. Conflict recorded, not weakened: the brief asks both for read-only GitHub access and for removing the remote artifact after pickup. Deleting an artifact needs
  Actions write access. The script deletes only when the owner provides `BUTLER_RECORDING_DELETE_TOKEN` on the Mini; otherwise the one-day retention removes it
  and the marker says `remote_removed: false`.
- C4. A webhook needs a URL GitHub can reach. How the Mini's loopback listener is exposed (tunnel or relay) is the owner's decision.
- C5. For a pull request the exact SHA is the PR head (`github.event.pull_request.head.sha`), not the merge commit GitHub checks out; the manifest also keeps nothing secret.
- C6. Pull requests from forks get no repository variables, so they upload no transfer artifact; this is a limit, not a hidden skip (the step is skipped by its condition).
- C8. `gh event listen` does not replay events missed while disconnected and its subscriptions expire after 24 hours (slice brief t_f83e2723). Hence the relay's
  startup read and its exit-on-end behaviour; a PR whose head moves while the relay is down is picked up only for the current head.
- C9. The exact flags of `gh event listen` and the exact shape of its output lines were not verifiable here (`gh` could not be run). The relay therefore takes the
  command from `BUTLER_RECORDING_EVENT_COMMAND` (must contain `{pr}`), and treats any line as a possible trigger unless it is JSON with a different `type`.
  Because identity is re-read from GitHub, a wrong guess about the payload can cost an extra read, not a wrong delivery; a wrong command shows up at first start.
- C7. Recording slows tests and makes the real-stack job write megabytes per test; the job timeout (25 minutes) is unchanged and unmeasured here.

## Open questions (not answered by the owner)

1. Delivery for pushes to `main`, scheduled and manual runs (OPEN, not decided): a tunnel or relay for the inbound webhook (C4), a repository-wide `gh event` subscription (not available to this account), or a scheduled/manual delivery run. And whether a deletion token may be issued (C3).
2. Whether CI should fail when packing recordings fails (as written, that step fails the job loudly).
3. Whether the 1280x720 default viewport shown in the index is enough where a test resizes the page itself.

## Database and grants

No migration, no database change, no grant. Nothing here awaits owner approval for a migration. Repository variable, webhook, key and token creation are owner
actions on GitHub and on the Mini (listed in `convergence.md`).
