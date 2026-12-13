# Browser recordings (video + interactive trace)

Synthetic Playwright runs retain traces for passing and failing tests, and videos for tests that open browser pages. API-only tests that open no page produce a trace alone. Output never goes into Git.
The private root is `BUTLER_RECORDINGS_DIR` (default `~/Movies/Butler Playwright`, created with mode 700).

| Lane | Command | Run folder |
|---|---|---|
| Real stack (Docker Compose, `frontend/e2e`) | `bash scripts/test-containers.sh` (needs `BUTLER_BROWSER_TESTS=1`, Linux CI conditions for `test-ci-browser.sh`) | `local/<sha>/<UTC>-real-stack-<pid>/` |
| Mocked / component (`frontend/browser`) | `bash scripts/test-local-browser.sh [spec file …]` | `local/<sha>/<UTC>-mocked-local-<pid>/` |
| Manual walkthrough | `bash scripts/record-manual.sh --url http://127.0.0.1:18080/ --label name [--spec N --gate G]` | `local/<sha>/<UTC>-manual-<pid>/<UTC>-manual-<label>/` |
| GitHub CI (delivered) | automatic, see below | `github-ci/<sha>/<run>-<attempt>/` |

`<sha>` is the exact commit (`-dirty` is appended locally when the tree has uncommitted changes). Each Playwright invocation gets its own
sub-folder (`<UTC>-<config>-<pid>/`) because Playwright empties its output folder at start. Inside: `invocation.json`,
`report.json`, `test-results/<test>/video.webm` and `trace.zip`. Each run folder has `index.json` and `index.md`; the root has
`INDEX.md` listing every run. Open a trace with `npx playwright show-trace <trace.zip>` (from `frontend/`).

The shared settings live in `frontend/recording.config.ts` and are used by `playwright.config.ts` and `playwright.local.config.ts`;
`ignoreHTTPSErrors` stays `false`, test selection and exit status are untouched, screenshots keep their old setting.
`scripts/recording.py` creates the folders, builds the index and packs the CI transfer archive.

Docker (bash 3.2 compatible): `eval "$(python3 scripts/recording.py begin --lane real-stack)"`, then
`REC=(); while IFS= read -r line; do REC+=("$line"); done < <(python3 scripts/recording.py docker-args)` and
`docker run "${REC[@]}" … bash scripts/test-ci-browser.sh <spec>`; the container writes to `/recordings`, which is the host run folder.
Afterwards `python3 scripts/recording.py index "$BUTLER_RECORDING_RUN_DIR"`. Do not pass `--output` or `--trace`: the shared config already sets them.

## Index content

`index.md` / `index.json`: spec and gate (when given), exact SHA, run and attempt, lane, browser and viewport (1280x720 default; a test may resize),
synthetic environment, scenario, outcome, relative video and trace links, named steps, error text of failures, skipped prerequisites, remaining checks.
For gates with non-UI evidence attach the exact receipts, which are copied into `receipts/` with their SHA-256 and linked, and the index states the
browser segment's limits:

```
python3 scripts/recording.py annotate "<run folder>" --spec 107 --gate "Gate 8" \
  --receipt "restore=/path/restore-receipt.json" --skipped "no real connector" --remaining "owner acceptance"
```

## GitHub delivery (event driven, no polling)

1. **Workflow.** In the `containers` job of `.github/workflows/ci.yml` the recordings of the job are packed with `scripts/recording.py pack`
   (a manifest with run id, attempt, exact head SHA and a SHA-256 of every file), encrypted with `age` to the Mini's public key, and uploaded as
   `butler-recordings-<run>-<attempt>-<sha>-containers` with `retention-days: 1`. Raw video and traces are never uploaded. This happens only when the
   repository variable `BUTLER_RECORDING_AGE_RECIPIENT` (a public key, not a secret) is set; pull requests from forks do not receive variables, so
   they produce no transfer artifact.
2. **Event (pull requests: outbound relay, no public endpoint).** `scripts/recording_event_relay.py --pr <number>` keeps one outbound
   `gh event listen` stream scoped to that one pull request (`com.github.pull_request.check_suite.status.changed.v1`). The event is only a
   trigger. At startup and on every event the relay reads the current state with the authenticated `gh api` (the pull request head SHA, the
   `ci.yml` runs for that SHA, the exact run attempt), requires those answers to agree, and hands the run to the pickup step below. It never
   takes run, attempt or SHA from the event payload. `gh event listen` does not replay events missed while disconnected and its subscription
   expires after 24 hours, so the relay exits (status 75) when the stream ends; the user LaunchAgent with `KeepAlive` starts it again and the
   startup read catches up. No tunnel, no inbound listener, no repository-wide subscription, no polling loop. Pushes to `main`, scheduled and
   manual runs are **not** delivered by this path (they have no pull request to scope to); that lane is open, see `convergence.md`.
   The older inbound alternative, `scripts/recording_listener.py` (a `workflow_run` webhook with HMAC check and spool), is kept but is not
   enabled and needs a reachable URL.
3. **Pickup.** `scripts/recording_delivery.py` (unchanged by the relay) checks the run (id, attempt, SHA, repository) against GitHub, downloads the artifact with
   `gh api` (read access to Actions only), decrypts with the private key that exists only on the Mini, verifies the manifest and every checksum,
   and moves the result by one rename to `~/Movies/Butler Playwright/github-ci/<sha>/<run>-<attempt>/`. A marker in
   `github-ci/.delivered/` makes a second call a no-op, so a replay or a listener restart is harmless. Replay by hand:
   `python3 scripts/recording_delivery.py --repository OWNER/NAME --event-file payload.json`.
4. **Remote removal.** The artifact is deleted after pickup only if `BUTLER_RECORDING_DELETE_TOKEN` is set on the Mini (deleting needs Actions write
   access, which the read-only access does not have). Without it the artifact expires after one day; the marker says `remote_removed: false`.

Relay environment on the Mini (outside the repo): `BUTLER_RECORDING_REPOSITORY=OWNER/NAME`, `BUTLER_RECORDING_EVENT_COMMAND` (the `gh event listen`
command with `{pr}` where the pull request number goes; the relay refuses a command without `{pr}`; the exact flags depend on the installed
`gh event` version and were not verified in this slice), optional `BUTLER_RECORDING_AGE_IDENTITY` (default `~/.config/butler-recordings/age.key`,
mode 600), optional `BUTLER_RECORDING_DELETE_TOKEN`. Start it with `python3 scripts/recording_event_relay.py --pr <number>` in the same user
LaunchAgent slot (`KeepAlive`) that the webhook listener would have used. The one-time owner steps (key, variable, relay start) are listed in the
tooling slice's `convergence.md`.

Inbound alternative (not enabled): `scripts/recording_listener.py` needs `BUTLER_RECORDING_REPOSITORY`, `BUTLER_RECORDING_WEBHOOK_SECRET_FILE` (owner-only file),
optional `BUTLER_RECORDING_LISTEN_PORT` (default 8765), and a URL GitHub can reach; that exposure is the owner's decision (open question 1 in `spec.md`).
