# Browser recordings (video + interactive trace)

Every synthetic Playwright run records a video and a trace for every test, passing or failing. Output never goes into Git.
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
2. **Event.** GitHub sends a `workflow_run` `completed` webhook (every conclusion; PR, push to main, manual and scheduled runs) to
   `scripts/recording_listener.py` on the Mini. The listener binds to 127.0.0.1, verifies the HMAC signature, writes the event to a spool folder,
   answers 202, and processes it from a blocking queue. At startup it replays whatever is left in the spool.
3. **Pickup.** `scripts/recording_delivery.py` checks the run (id, attempt, SHA, repository) against GitHub, downloads the artifact with
   `gh api` (read access to Actions only), decrypts with the private key that exists only on the Mini, verifies the manifest and every checksum,
   and moves the result by one rename to `~/Movies/Butler Playwright/github-ci/<sha>/<run>-<attempt>/`. A marker in
   `github-ci/.delivered/` makes a second call a no-op, so a replay or a listener restart is harmless. Replay by hand:
   `python3 scripts/recording_delivery.py --repository OWNER/NAME --event-file payload.json`.
4. **Remote removal.** The artifact is deleted after pickup only if `BUTLER_RECORDING_DELETE_TOKEN` is set on the Mini (deleting needs Actions write
   access, which the read-only access does not have). Without it the artifact expires after one day; the marker says `remote_removed: false`.

Listener environment on the Mini (outside the repo): `BUTLER_RECORDING_REPOSITORY=OWNER/NAME`,
`BUTLER_RECORDING_WEBHOOK_SECRET_FILE` (owner-only file), optional `BUTLER_RECORDING_AGE_IDENTITY` (default `~/.config/butler-recordings/age.key`, mode 600),
`BUTLER_RECORDING_LISTEN_PORT` (default 8765), optional `BUTLER_RECORDING_DELETE_TOKEN`. Start it with `python3 scripts/recording_listener.py`
under a user LaunchAgent with `KeepAlive`. The one-time owner steps (key, webhook, tunnel, variable) are listed in the tooling slice's `convergence.md`.
