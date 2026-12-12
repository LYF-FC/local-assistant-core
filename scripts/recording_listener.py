#!/usr/bin/env python3
"""Mini-side webhook listener: GitHub pushes a workflow_run "completed" event, the recordings are picked up. No polling.

Binds to loopback only; the owner exposes it to GitHub (tunnel or relay, see docs/BROWSER_RECORDINGS.md). Every request
must carry a valid HMAC signature made with the secret in BUTLER_RECORDING_WEBHOOK_SECRET_FILE (owner-only file on the Mini).
A verified event is written to a spool folder before it is acknowledged; the spool file is removed only after delivery
succeeds, so a crash or restart replays it (delivery is idempotent). Spool files left over are processed once at startup.
"""

import hashlib
import hmac
import json
import os
import queue
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recording  # noqa: E402
import recording_delivery  # noqa: E402

MAX_BODY = 1 << 20


def signature_ok(secret: bytes, body: bytes, header: str) -> bool:
    expected = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header or "")


def spool_event(spool: Path, payload: dict) -> Path:
    run = payload.get("workflow_run") or {}
    name = f"run-{run.get('id')}-{run.get('run_attempt')}.json"
    recording.private_dir(spool)
    temporary = spool / (name + ".tmp")
    with temporary.open("w") as handle:
        json.dump(payload, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, spool / name)
    return spool / name


def process(path: Path, *, root: Path, repository: str, identity: Path, token) -> str:
    try:
        outcome = recording_delivery.deliver(json.loads(path.read_text()), root=root, repository=repository, identity=identity, delete_token=token)
    except recording_delivery.Refused as error:
        print(f"{path.name}: refused: {error}", file=sys.stderr, flush=True)
        return "refused"  # kept in the spool for inspection, replay by restart or GitHub redelivery
    path.unlink(missing_ok=True)
    print(f"{path.name}: {outcome}", flush=True)
    return outcome


def serve(host="127.0.0.1", port=8765):
    root = recording.root_dir()
    spool = root / "github-ci" / ".spool"
    repository = os.environ["BUTLER_RECORDING_REPOSITORY"]
    secret = Path(os.environ["BUTLER_RECORDING_WEBHOOK_SECRET_FILE"]).read_bytes().strip()
    identity = Path(os.environ.get("BUTLER_RECORDING_AGE_IDENTITY", str(Path.home() / ".config/butler-recordings/age.key")))
    token = os.environ.get("BUTLER_RECORDING_DELETE_TOKEN")
    work: queue.Queue = queue.Queue()
    recording.private_dir(spool)
    for leftover in sorted(spool.glob("run-*.json")):
        work.put(leftover)  # restart: replay whatever was acknowledged but not finished

    def worker():
        while True:  # blocks on the queue; there is nothing to poll
            process(work.get(), root=root, repository=repository, identity=identity, token=token)

    threading.Thread(target=worker, daemon=True).start()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if 0 < length <= MAX_BODY else b""
            if not body or not signature_ok(secret, body, self.headers.get("X-Hub-Signature-256", "")):
                return self.reply(401)
            if self.headers.get("X-GitHub-Event") != "workflow_run":
                return self.reply(204)  # ping and anything else
            try:
                payload = json.loads(body)
                if payload.get("action") != "completed":
                    return self.reply(204)
                recording_delivery.parse_event(payload, repository)
            except (ValueError, recording_delivery.Refused):
                return self.reply(400)
            work.put(spool_event(spool, payload))
            return self.reply(202)

        def reply(self, code):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    serve(port=int(os.environ.get("BUTLER_RECORDING_LISTEN_PORT", "8765")))
