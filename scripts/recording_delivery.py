#!/usr/bin/env python3
"""Pick up one finished GitHub CI run's encrypted browser recordings on the Mini. Runs only when called (by
scripts/recording_listener.py on a workflow_run "completed" webhook, or by hand to replay); it never polls.

Safe to repeat and to restart: work happens in a private staging folder, the final folder appears by one rename, and a
marker file records completion. A second call for the same run and attempt does nothing (or only finishes remote removal).
Needs on the Mini only: the gh CLI logged in with read access to Actions, the age CLI, and the age private key file
(BUTLER_RECORDING_AGE_IDENTITY, default ~/.config/butler-recordings/age.key, mode 600, never in the repo).
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recording  # noqa: E402

SHA = re.compile(r"[0-9a-f]{40}")
DIGITS = re.compile(r"\d+")
REPOSITORY = re.compile(r"[\w.-]+/[\w.-]+")
EVENTS = {"pull_request", "push", "workflow_dispatch", "schedule"}
NAME = "butler-recordings-{run}-{attempt}-{sha}-"
MAX_ARTIFACT_BYTES = 2 * 1024**3


class Refused(Exception):
    """The run, artifact or archive is not what it must be; nothing is kept."""


def gh(args, *, binary=None, token=None, output=None):
    env = dict(os.environ)
    if token:
        env["GH_TOKEN"] = token
    command = [binary or os.environ.get("BUTLER_GH_BIN", "gh"), "api", *args]
    if output:
        result = subprocess.run(command, stdout=output, stderr=subprocess.PIPE, env=env, check=False)
    else:
        result = subprocess.run(command, capture_output=True, env=env, check=False)
    if result.returncode != 0:
        raise Refused(f"gh api {args[-1]} failed: {(result.stderr or b'').decode(errors='replace')[:200]}")
    return result.stdout


def parse_event(payload, repository):
    run = payload.get("workflow_run") or {}
    repo = (payload.get("repository") or {}).get("full_name", "")
    fields = {"run": str(run.get("id", "")), "attempt": str(run.get("run_attempt", "")), "sha": run.get("head_sha", ""), "event": run.get("event", ""), "conclusion": run.get("conclusion")}
    if payload.get("action") != "completed" or run.get("status") != "completed":
        raise Refused("not a completed workflow run")
    if not (DIGITS.fullmatch(fields["run"]) and DIGITS.fullmatch(fields["attempt"]) and SHA.fullmatch(fields["sha"]) and REPOSITORY.fullmatch(repo)):
        raise Refused("run id, attempt, sha or repository is malformed")
    if repo != repository:
        raise Refused(f"run belongs to {repo}, not {repository}")
    if fields["event"] not in EVENTS:
        raise Refused(f"event {fields['event']} is not covered")
    return {**fields, "repository": repo}


def safe_extract_zip(path: Path, into: Path) -> Path:
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) != 1 or not re.fullmatch(r"[\w.-]+\.tar\.age", members[0].filename):
            raise Refused("transfer artifact must hold exactly one .tar.age file")
        target = into / "payload.tar.age"
        with archive.open(members[0]) as source, target.open("wb") as sink:
            shutil.copyfileobj(source, sink, 1 << 20)
    return target


def safe_extract_tar(path: Path, into: Path):
    with tarfile.open(path) as tar:
        for member in tar.getmembers():
            name = Path(member.name)
            ok_name = member.name == "manifest.json" or (name.parts[:1] == ("recordings",) and ".." not in name.parts and not name.is_absolute())
            if not ok_name or not (member.isfile() or member.isdir()):
                raise Refused(f"unexpected archive member {member.name!r}")
        tar.extractall(into, filter="data")


def decrypt(encrypted: Path, plain: Path, identity: Path):
    if not identity.is_file() or identity.stat().st_mode & 0o077:
        raise Refused(f"age identity {identity} must exist with mode 600 (owner-only)")
    repo_root = Path(__file__).resolve().parents[1]
    if repo_root in identity.resolve().parents:
        raise Refused("the age identity must not live inside the repository")
    result = subprocess.run([os.environ.get("BUTLER_AGE_BIN", "age"), "-d", "-i", str(identity), "-o", str(plain), str(encrypted)], capture_output=True, check=False)
    if result.returncode != 0:
        raise Refused("age could not decrypt the artifact (wrong key or tampered)")


def deliver(payload, *, root: Path, repository: str, identity: Path, delete_token=None, force=False):
    info = parse_event(payload, repository)
    run, attempt, sha = info["run"], info["attempt"], info["sha"]
    github = recording.private_dir(root / "github-ci")
    markers = recording.private_dir(github / ".delivered")
    marker = markers / f"{run}-{attempt}.json"
    with (github / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # one delivery at a time; a crash releases it
        state = recording.load(marker, None)
        if state and not force:
            if state.get("artifact_id") and not state.get("remote_removed"):
                state["remote_removed"] = remove_remote(repository, state["artifact_id"], delete_token)
                marker.write_text(json.dumps(state, indent=2) + "\n")
            return "already-delivered"
        for stale in (github / ".incoming").glob("*") if (github / ".incoming").is_dir() else []:
            shutil.rmtree(stale, ignore_errors=True)  # leftovers of an interrupted run; never trusted
        # The run on GitHub must be exactly the one the event names.
        remote = json.loads(gh([f"repos/{repository}/actions/runs/{run}/attempts/{attempt}"]))
        if (str(remote.get("id")), str(remote.get("run_attempt")), remote.get("head_sha")) != (run, attempt, sha):
            raise Refused("GitHub reports a different run, attempt or SHA than the event")
        listing = json.loads(gh([f"repos/{repository}/actions/runs/{run}/artifacts?per_page=100"]))
        prefix = NAME.format(run=run, attempt=attempt, sha=sha)
        found = [a for a in listing.get("artifacts", []) if a.get("name", "").startswith(prefix) and not a.get("expired")]
        if not found:
            marker.write_text(json.dumps({"status": "no-recordings", "run": run, "attempt": attempt, "sha": sha, "at": now()}, indent=2) + "\n")
            return "no-recordings"
        if len(found) != 1:
            raise Refused(f"expected one transfer artifact, found {len(found)}")
        artifact = found[0]
        if not DIGITS.fullmatch(str(artifact.get("id", ""))) or artifact.get("size_in_bytes", 0) > MAX_ARTIFACT_BYTES:
            raise Refused("artifact id or size is not acceptable")
        staging = recording.private_dir(github / ".incoming" / f"{run}-{attempt}-{os.getpid()}")
        try:
            with (staging / "download.zip").open("wb") as sink:
                gh([f"repos/{repository}/actions/artifacts/{artifact['id']}/zip"], output=sink)
            encrypted = safe_extract_zip(staging / "download.zip", staging)
            decrypt(encrypted, staging / "payload.tar", identity)
            unpacked = staging / "unpacked"
            safe_extract_tar(staging / "payload.tar", unpacked)
            manifest = json.loads((unpacked / "manifest.json").read_text())
            expected = {"repository": repository, "run_id": run, "attempt": attempt, "sha": sha}
            if manifest.get("schema_version") != 1 or any(manifest.get(k) != v for k, v in expected.items()):
                raise Refused("manifest run id, attempt, sha or repository does not match the event")
            if manifest.get("files") != recording.files_digest(unpacked / "recordings"):
                raise Refused("manifest file list or checksums do not match the contents")
            destination = github / sha / f"{run}-{attempt}"
            if destination.exists():
                if not (destination / "index.json").is_file():
                    raise Refused(f"{destination} already exists without an index; refusing to overwrite")
                # A previous attempt renamed the folder, then stopped before the marker: keep what is there.
            else:
                recording.private_dir(destination.parent)
                os.rename(unpacked / "recordings", destination)
            for path in [destination, *destination.rglob("*")]:
                path.chmod(0o700 if path.is_dir() else 0o600)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        recording.build_index(destination)
        state = {"status": "delivered", "run": run, "attempt": attempt, "sha": sha, "event": info["event"], "conclusion": info["conclusion"], "artifact_id": artifact["id"], "folder": f"{sha}/{run}-{attempt}", "at": now(), "remote_removed": False}
        marker.write_text(json.dumps(state, indent=2) + "\n")
        state["remote_removed"] = remove_remote(repository, artifact["id"], delete_token)
        marker.write_text(json.dumps(state, indent=2) + "\n")
        return "delivered"


def remove_remote(repository, artifact_id, token):
    """Needs a token that may delete artifacts; the read-only token cannot. Without one the artifact expires on its own (retention 1 day)."""
    if not token:
        return False
    try:
        gh(["-X", "DELETE", f"repos/{repository}/actions/artifacts/{artifact_id}"], token=token)
    except Refused:
        return False
    return True


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event-file", required=True, help="the workflow_run webhook payload (JSON)")
    parser.add_argument("--repository", default=os.environ.get("BUTLER_RECORDING_REPOSITORY", ""), help="owner/name the run must belong to")
    parser.add_argument("--identity", default=os.environ.get("BUTLER_RECORDING_AGE_IDENTITY", str(Path.home() / ".config/butler-recordings/age.key")))
    parser.add_argument("--force", action="store_true", help="redo a run that already has a marker")
    args = parser.parse_args(argv)
    try:
        outcome = deliver(json.loads(Path(args.event_file).read_text()), root=recording.root_dir(), repository=args.repository, identity=Path(args.identity), delete_token=os.environ.get("BUTLER_RECORDING_DELETE_TOKEN"), force=args.force)
    except Refused as error:
        print(f"Refused: {error}", file=sys.stderr)
        return 1
    print(outcome)
    return 0


if __name__ == "__main__":
    sys.exit(main())
