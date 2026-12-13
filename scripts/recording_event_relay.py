#!/usr/bin/env python3
"""Mini-side outbound relay: a PR-scoped `gh event listen` stream triggers pickup of that pull request's CI recordings.

No public endpoint, no tunnel, no inbound webhook, no repository-wide subscription, no polling. The Mini opens one
outbound connection (the command in BUTLER_RECORDING_EVENT_COMMAND, scoped to exactly one pull request) and blocks on it.

The event is only a trigger and is never trusted for identity. On every trigger, and once at startup (missed events are
not replayed by `gh event listen`, and its subscription expires after 24 hours), the relay reads the current state from
GitHub with the authenticated `gh api`: the pull request's head SHA, the Actions runs for that SHA, and the exact
run attempt. From that authenticated answer it builds the run description and hands it to
`recording_delivery.deliver` unchanged, which checks the run again, accepts only
`butler-recordings-<run>-<attempt>-<sha>-containers`, decrypts, verifies the manifest and every checksum, moves the
result by one rename and writes the idempotent `.delivered` marker. A duplicate trigger is therefore a no-op.

When the stream ends (disconnect or the 24 hour expiry) the relay exits with status 75; the user LaunchAgent with
KeepAlive starts it again, which reconciles once more. There is no retry loop and no sleep in this file.
"""

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recording  # noqa: E402
import recording_delivery as delivery  # noqa: E402

EVENT_TYPE = "com.github.pull_request.check_suite.status.changed.v1"
WORKFLOW_PATH = ".github/workflows/ci.yml"  # the only workflow that uploads the transfer artifact
STREAM_ENDED = 75


def authenticated_runs(repository: str, pr: str) -> list[dict]:
    """Run descriptions (workflow_run shaped) for the pull request's current head, built only from authenticated reads."""
    pull = json.loads(delivery.gh([f"repos/{repository}/pulls/{pr}"]))
    sha = (pull.get("head") or {}).get("sha", "")
    if not delivery.SHA.fullmatch(sha):
        raise delivery.Refused("GitHub returned no valid head SHA for the pull request")
    if ((pull.get("base") or {}).get("repo") or {}).get("full_name") != repository:
        raise delivery.Refused("the pull request does not belong to the configured repository")
    listing = json.loads(delivery.gh([f"repos/{repository}/actions/runs?head_sha={sha}&event=pull_request&per_page=100"]))
    payloads = []
    for run in listing.get("workflow_runs", []):
        if run.get("head_sha") != sha or run.get("path", "").split("@")[0] != WORKFLOW_PATH:
            continue
        run_id, attempt = str(run.get("id", "")), str(run.get("run_attempt", ""))
        if not (delivery.DIGITS.fullmatch(run_id) and delivery.DIGITS.fullmatch(attempt)):
            raise delivery.Refused("run id or attempt is malformed")
        exact = json.loads(delivery.gh([f"repos/{repository}/actions/runs/{run_id}/attempts/{attempt}"]))
        if (str(exact.get("id")), str(exact.get("run_attempt")), exact.get("head_sha")) != (run_id, attempt, sha):
            raise delivery.Refused("the run attempt lookup disagrees with the pull request head or the run listing")
        if exact.get("status") != "completed":
            continue  # this check suite is still running; its own completion event will come
        payloads.append({"action": "completed", "repository": {"full_name": repository}, "workflow_run": exact})
    return payloads


def reconcile(*, repository, pr, root, identity, delete_token=None, log=print) -> list[str]:
    outcomes = []
    try:
        payloads = authenticated_runs(repository, pr)
    except delivery.Refused as error:
        log(f"PR {pr}: refused: {error}")
        return ["refused"]
    if not payloads:
        log(f"PR {pr}: no completed run to pick up yet")
    for payload in payloads:
        run = payload["workflow_run"]
        label = f"run {run.get('id')}-{run.get('run_attempt')}"
        try:
            outcome = delivery.deliver(payload, root=root, repository=repository, identity=identity, delete_token=delete_token)
        except delivery.Refused as error:
            log(f"PR {pr}: {label}: refused: {error}")
            outcome = "refused"
        else:
            log(f"PR {pr}: {label}: {outcome}")
        outcomes.append(outcome)
    return outcomes


def is_trigger(line: str) -> bool:
    """The payload is not trusted; it only decides whether to look. Unparseable or untyped lines still trigger one authenticated read."""
    line = line.strip()
    if not line:
        return False
    try:
        data = json.loads(line)
    except ValueError:
        return True
    kind = data.get("type") if isinstance(data, dict) else None
    return not isinstance(kind, str) or kind == EVENT_TYPE


def relay(lines, **kwargs) -> int:
    """Reconcile once, then once per trigger line; returns when the stream ends."""
    reconcile(**kwargs)
    for line in lines:  # blocks on the outbound stream
        if is_trigger(line):
            reconcile(**kwargs)
    return STREAM_ENDED


def command_for(template: str, pr: str) -> list[str]:
    if not delivery.DIGITS.fullmatch(pr):
        raise ValueError("the pull request number must be digits")
    if "{pr}" not in template:
        raise ValueError("BUTLER_RECORDING_EVENT_COMMAND must contain {pr}: the subscription must be scoped to one pull request")
    return shlex.split(template.replace("{pr}", pr))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pr", required=True, help="the one pull request number to follow")
    parser.add_argument("--repository", default=os.environ.get("BUTLER_RECORDING_REPOSITORY", ""), help="owner/name")
    parser.add_argument("--identity", default=os.environ.get("BUTLER_RECORDING_AGE_IDENTITY", str(Path.home() / ".config/butler-recordings/age.key")))
    args = parser.parse_args(argv)
    if not delivery.REPOSITORY.fullmatch(args.repository):
        parser.error("--repository (or BUTLER_RECORDING_REPOSITORY) must be owner/name")
    try:
        command = command_for(os.environ.get("BUTLER_RECORDING_EVENT_COMMAND", ""), args.pr)
    except ValueError as error:
        parser.error(str(error))
    stream = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    try:
        return relay(stream.stdout, repository=args.repository, pr=args.pr, root=recording.root_dir(), identity=Path(args.identity), delete_token=os.environ.get("BUTLER_RECORDING_DELETE_TOKEN"), log=lambda text: print(text, flush=True))
    finally:
        stream.terminate()


if __name__ == "__main__":
    sys.exit(main())
