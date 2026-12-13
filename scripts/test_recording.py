"""Offline tests for browser recording layout, index, transfer packing and delivery. Synthetic data only, no network.

Run: python3 -B scripts/test_recording.py
GitHub (gh) and age are replaced by small stand-ins, so this proves our checks (identity of the run, manifest, replay),
not the real GitHub download or real age encryption: those need the owner's key and a real run.
"""

import datetime
import hashlib
import hmac
import json
import os
import stat
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recording  # noqa: E402
import recording_delivery as delivery  # noqa: E402
import recording_event_relay as relay  # noqa: E402
import recording_listener as listener  # noqa: E402

SHA = "a" * 40
REPO = "example/synthetic"


def make_run(root: Path, outcome="expected", with_video=True):
    run = root / "github-ci" / SHA / "77-2"
    inv = run / "20260101T000000Z-local-1"
    test_dir = inv / "test-results" / "recording-selftest-abc"
    test_dir.mkdir(parents=True)
    (inv / "invocation.json").write_text(json.dumps({"config": "local", "lane": "mocked-local", "viewport": {"width": 1280, "height": 720}}))
    attachments = []
    if with_video:
        (test_dir / "video.webm").write_bytes(b"webm")
        (test_dir / "trace.zip").write_bytes(b"zip")
        attachments = [{"name": "video", "path": "/runner/work/x/test-results/recording-selftest-abc/video.webm"}, {"name": "trace", "path": "/runner/work/x/test-results/recording-selftest-abc/trace.zip"}]
    report = {"suites": [{"specs": [{"title": "a scenario", "file": "recording-selftest.spec.ts", "tests": [{"status": outcome, "projectName": "chromium", "results": [{"attachments": attachments, "steps": [{"title": "open"}], "error": {"message": "\x1b[31mboom\x1b[39m"}}]}]}]}]}
    (inv / "report.json").write_text(json.dumps(report))
    return run


class Layout(unittest.TestCase):
    def test_local_and_ci_folders_carry_sha_run_and_attempt(self):
        now = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.timezone.utc)
        local = recording.run_dir({"BUTLER_RECORDINGS_DIR": "/r"}, SHA, now, 9, "real-stack")
        self.assertEqual(local, Path("/r/local") / SHA / "20260102T030405Z-real-stack-9")
        ci = recording.run_dir({"BUTLER_RECORDINGS_DIR": "/r", "GITHUB_RUN_ID": "55", "GITHUB_RUN_ATTEMPT": "3"}, SHA, now, 9)
        self.assertEqual(ci, Path("/r/github-ci") / SHA / "55-3")
        self.assertEqual(recording.run_dir({"BUTLER_RECORDINGS_DIR": "/r"}, "../evil", now, 9).parts[-2], "unknown-sha")
        self.assertEqual(recording.root_dir({}), Path.home() / "Movies" / "Butler Playwright")

    def test_begin_makes_private_folders_and_nested_runs_share_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = type("A", (), {"lane": "mocked", "spec": "107", "gate": "g", "environment": "synthetic"})()
            exports = recording.begin(args, {"BUTLER_RECORDINGS_DIR": tmp + "/root"})
            run = Path(exports["BUTLER_RECORDING_RUN_DIR"])
            self.assertEqual(stat.S_IMODE((Path(tmp) / "root").stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(run.stat().st_mode), 0o700)
            self.assertEqual(recording.begin(args, {"BUTLER_RECORDING_RUN_DIR": str(run)}), {})


class Index(unittest.TestCase):
    def test_index_links_video_and_trace_relatively_and_reports_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp), outcome="unexpected")
            index = recording.build_index(run)
            entry = index["entries"][0]
            self.assertEqual((entry["outcome"], index["sha"], index["run_id"], index["attempt"]), ("failed", SHA, "77", "2"))
            self.assertTrue(entry["video"].endswith("video.webm") and not entry["video"].startswith("/"))
            self.assertTrue((run / entry["trace"]).is_file())
            self.assertEqual(entry["error"], "boom")
            self.assertIn("[video]", (run / "index.md").read_text())
            self.assertIn(SHA[:12], (Path(tmp) / "INDEX.md").read_text())

    def test_missing_files_are_not_linked_and_receipts_are_copied_with_limits_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = make_run(Path(tmp), with_video=False)
            receipt = Path(tmp) / "restore.txt"
            receipt.write_text("restore ok")
            recording.annotate(type("A", (), {"run_dir": str(run), "receipt": [f"restore={receipt}"], "skipped": ["no real connector"], "remaining": ["owner acceptance"], "spec": "107", "gate": "Gate 8"})())
            index = json.loads((run / "index.json").read_text())
            self.assertIsNone(index["entries"][0]["video"])
            self.assertEqual(index["receipts"][0]["path"], "receipts/restore.txt")
            self.assertIn("only by the linked receipts", index["browser_limits"])
            self.assertIn("no real connector", (run / "index.md").read_text())


def fake_tools(tmp: Path, zip_bytes: bytes, run="77", attempt="2", sha=SHA, artifacts=1):
    """gh and age stand-ins: gh answers from files; age 'decrypts' by copying."""
    data = tmp / "gh-data"
    data.mkdir()
    (data / "run.json").write_text(json.dumps({"id": int(run), "run_attempt": int(attempt), "head_sha": sha, "status": "completed", "conclusion": "failure", "event": "pull_request"}))
    (data / "pull.json").write_text(json.dumps({"head": {"sha": sha}, "base": {"repo": {"full_name": REPO}}}))
    (data / "runs.json").write_text(json.dumps({"workflow_runs": [{"id": int(run), "run_attempt": int(attempt), "head_sha": sha, "event": "pull_request", "path": ".github/workflows/ci.yml"}]}))
    name = f"butler-recordings-{run}-{attempt}-{sha}-containers"
    (data / "artifacts.json").write_text(json.dumps({"artifacts": [{"id": 900 + n, "name": name, "size_in_bytes": len(zip_bytes), "expired": False} for n in range(artifacts)]}))
    (data / "artifact.zip").write_bytes(zip_bytes)
    gh = tmp / "gh"
    gh.write_text(f"""#!/bin/bash
echo "$@" >> {data}/calls
case "$*" in
  *"-X DELETE"*) exit 0;;
  *"/pulls/"*) cat {data}/pull.json;;
  *"actions/runs?"*) cat {data}/runs.json;;
  *"/attempts/"*) cat {data}/run.json;;
  *"/zip") cat {data}/artifact.zip;;
  *"/artifacts"*) cat {data}/artifacts.json;;
  *) exit 1;;
esac
""")
    age = tmp / "age"
    age.write_text('#!/bin/bash\nargs=("$@"); out=""; for ((i=0;i<${#args[@]};i++)); do [[ "${args[$i]}" == -o ]] && out="${args[$((i+1))]}"; done\ncp "${@: -1}" "$out"\n')
    for tool in (gh, age):
        tool.chmod(0o755)
    identity = tmp / "identity.key"
    identity.write_text("AGE-SECRET-KEY-SYNTHETIC-PLACEHOLDER\n")
    identity.chmod(0o600)
    os.environ["BUTLER_GH_BIN"], os.environ["BUTLER_AGE_BIN"] = str(gh), str(age)
    return data, identity


def transfer_zip(tmp: Path, src: Path, **overrides):
    tar = tmp / "r.tar"
    recording.pack(type("A", (), {"src": str(src), "out": str(tar), "repository": REPO, "run": "77", "attempt": "2", "sha": SHA, "event": "pull_request", "job": "containers", **overrides})())
    out = tmp / "t.zip"
    with zipfile.ZipFile(out, "w") as archive:
        archive.write(tar, "recordings.tar.age")  # the stand-in age leaves the tar unchanged
    return out.read_bytes()


def event(**run):
    return {"action": "completed", "repository": {"full_name": REPO}, "workflow_run": {"id": 77, "run_attempt": 2, "head_sha": SHA, "status": "completed", "conclusion": "failure", "event": "pull_request", **run}}


class Delivery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.source = make_run(self.path / "runner", outcome="unexpected")
        (self.path / "mini").mkdir()

    def run_delivery(self, zip_bytes, payload=None, **kwargs):
        data, identity = self.tools(zip_bytes, **kwargs)
        return data, delivery.deliver(payload or event(), root=self.path / "mini", repository=REPO, identity=identity)

    def tools(self, zip_bytes, **kwargs):
        folder = self.path / f"tools{len(list(self.path.glob('tools*')))}"
        folder.mkdir()
        return fake_tools(folder, zip_bytes, **kwargs)

    def test_delivery_is_idempotent_private_and_keeps_run_attempt_and_sha(self):
        data, outcome = self.run_delivery(transfer_zip(self.path, self.source))
        self.assertEqual(outcome, "delivered")
        final = self.path / "mini" / "github-ci" / SHA / "77-2"
        self.assertTrue((final / "index.md").is_file())
        self.assertEqual(stat.S_IMODE(final.stat().st_mode), 0o700)
        marker = json.loads((self.path / "mini/github-ci/.delivered/77-2.json").read_text())
        self.assertEqual((marker["sha"], marker["run"], marker["attempt"]), (SHA, "77", "2"))
        calls = (data / "calls").read_text()
        self.assertNotIn("DELETE", calls)  # no delete token configured: stays false, never silently claimed
        self.assertFalse(marker["remote_removed"])
        before = calls
        self.assertEqual(delivery.deliver(event(), root=self.path / "mini", repository=REPO, identity=self.path / "tools0/identity.key"), "already-delivered")
        self.assertEqual((data / "calls").read_text(), before)  # replay after a restart makes no further GitHub call

    def test_remote_artifact_is_removed_when_a_delete_token_exists(self):
        data, identity = self.tools(transfer_zip(self.path, self.source))
        self.assertEqual(delivery.deliver(event(), root=self.path / "mini", repository=REPO, identity=identity, delete_token="synthetic"), "delivered")
        self.assertIn("-X DELETE", (data / "calls").read_text())
        self.assertTrue(json.loads((self.path / "mini/github-ci/.delivered/77-2.json").read_text())["remote_removed"])

    def test_wrong_sha_attempt_or_repository_is_refused(self):
        zipped = transfer_zip(self.path, self.source)
        with self.assertRaises(delivery.Refused):  # GitHub reports another SHA than the event names
            self.run_delivery(zipped, sha="b" * 40)
        with self.assertRaisesRegex(delivery.Refused, "manifest run id"):
            self.run_delivery(transfer_zip(self.path, self.source, sha="c" * 40), payload=event())
        with self.assertRaises(delivery.Refused):
            delivery.parse_event(event(), "other/repo")
        with self.assertRaises(delivery.Refused):
            delivery.parse_event(event(event="pull_request_target"), REPO)
        self.assertFalse(any((self.path / "mini/github-ci/.delivered").glob("*.json")))

    def test_tampered_content_and_unsafe_archive_members_are_refused(self):
        tar = self.path / "r.tar"
        recording.pack(type("A", (), {"src": str(self.source), "out": str(tar), "repository": REPO, "run": "77", "attempt": "2", "sha": SHA, "event": "push", "job": "containers"})())
        altered = self.path / "altered.tar"
        with tarfile.open(tar) as before, tarfile.open(altered, "w") as after:
            for member in before.getmembers():
                if member.name.endswith("video.webm"):
                    member.size = len(b"tampered")
                    after.addfile(member, __import__("io").BytesIO(b"tampered"))
                else:
                    after.addfile(member, before.extractfile(member) if member.isfile() else None)
        zipped = self.path / "altered.zip"
        with zipfile.ZipFile(zipped, "w") as archive:
            archive.write(altered, "recordings.tar.age")
        with self.assertRaisesRegex(delivery.Refused, "checksums"):
            self.run_delivery(zipped.read_bytes())
        evil = self.path / "evil.tar"
        with tarfile.open(evil, "w") as handle:
            handle.addfile(tarfile.TarInfo("../escape.txt"))
        with self.assertRaises(delivery.Refused):
            delivery.safe_extract_tar(evil, self.path / "out")
        self.assertFalse((self.path / "escape.txt").exists())
        self.assertFalse((self.path / "mini/github-ci" / SHA).exists())

    def test_identity_must_be_owner_only(self):
        data, identity = self.tools(transfer_zip(self.path, self.source))
        identity.chmod(0o644)
        with self.assertRaises(delivery.Refused):
            delivery.deliver(event(), root=self.path / "mini", repository=REPO, identity=identity)

    def test_no_artifact_is_recorded_once(self):
        data, identity = self.tools(b"", artifacts=0)
        self.assertEqual(delivery.deliver(event(), root=self.path / "mini", repository=REPO, identity=identity), "no-recordings")


class Listener(unittest.TestCase):
    def test_signature_and_spool_replay(self):
        body = b'{"a":1}'
        good = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
        self.assertTrue(listener.signature_ok(b"s", body, good))
        self.assertFalse(listener.signature_ok(b"s", body, "sha256=00"))
        self.assertFalse(listener.signature_ok(b"s", body, ""))
        with tempfile.TemporaryDirectory() as tmp:
            first = listener.spool_event(Path(tmp) / "spool", event())
            second = listener.spool_event(Path(tmp) / "spool", event())
            self.assertEqual(first, second)  # a GitHub redelivery overwrites, never duplicates
            self.assertEqual(stat.S_IMODE(first.parent.stat().st_mode), 0o700)


class Relay(unittest.TestCase):
    """The outbound `gh event listen` relay: the event is only a trigger, identity comes from authenticated reads."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        source = make_run(self.path / "runner", outcome="unexpected")
        (self.path / "mini").mkdir()
        (self.path / "tools").mkdir()
        self.data, self.identity = fake_tools(self.path / "tools", transfer_zip(self.path, source))
        self.log = []
        self.args = {"repository": REPO, "pr": "5", "root": self.path / "mini", "identity": self.identity, "log": self.log.append}

    def calls(self):
        return (self.data / "calls").read_text()

    def test_startup_reconcile_delivers_then_events_are_harmless_duplicates(self):
        self.assertEqual(relay.reconcile(**self.args), ["delivered"])
        self.assertTrue((self.path / "mini/github-ci" / SHA / "77-2" / "index.md").is_file())
        downloads = self.calls().count("/zip")
        lines = [json.dumps({"type": relay.EVENT_TYPE, "data": {"head_sha": "f" * 40}}), "not json at all", json.dumps({"type": "com.github.other.v1"}), ""]
        self.assertEqual(relay.relay(lines, **self.args), relay.STREAM_ENDED)
        self.assertEqual(self.calls().count("/zip"), downloads)  # duplicates make no second download
        self.assertEqual(self.log.count("PR 5: run 77-2: already-delivered"), 3)  # startup + typed event + unparseable event; the other type and blank are ignored

    def test_identity_comes_from_github_not_from_the_event_payload(self):
        forged = json.dumps({"type": relay.EVENT_TYPE, "data": {"id": 1, "run_attempt": 9, "head_sha": "d" * 40}})
        relay.relay([forged], **self.args)
        self.assertEqual(json.loads((self.path / "mini/github-ci/.delivered/77-2.json").read_text())["sha"], SHA)
        self.assertFalse(any("d" * 40 in call for call in self.calls().splitlines()))
        self.assertFalse((self.path / "mini/github-ci" / ("d" * 40)).exists())

    def test_running_other_workflow_and_foreign_pull_request_are_not_delivered(self):
        runs = json.loads((self.data / "runs.json").read_text())
        runs["workflow_runs"][0]["path"] = ".github/workflows/other.yml"
        (self.data / "runs.json").write_text(json.dumps(runs))
        self.assertEqual(relay.reconcile(**self.args), [])
        runs["workflow_runs"][0]["path"] = ".github/workflows/ci.yml"
        (self.data / "runs.json").write_text(json.dumps(runs))
        attempt = json.loads((self.data / "run.json").read_text())
        (self.data / "run.json").write_text(json.dumps({**attempt, "status": "in_progress"}))
        self.assertEqual(relay.reconcile(**self.args), [])
        self.assertFalse(any((self.path / "mini/github-ci/.delivered").glob("*.json")))
        (self.data / "pull.json").write_text(json.dumps({"head": {"sha": SHA}, "base": {"repo": {"full_name": "other/repo"}}}))
        self.assertEqual(relay.reconcile(**self.args), ["refused"])

    def test_wrong_metadata_is_refused_and_logged_without_stopping(self):
        (self.data / "run.json").write_text(json.dumps({"id": 77, "run_attempt": 2, "head_sha": "b" * 40, "status": "completed", "event": "pull_request"}))
        self.assertEqual(relay.reconcile(**self.args), ["refused"])
        self.assertFalse(any((self.path / "mini/github-ci/.delivered").glob("*.json")))

    def test_command_must_be_scoped_to_one_pull_request(self):
        self.assertEqual(relay.command_for("gh event listen --pr {pr}", "5"), ["gh", "event", "listen", "--pr", "5"])
        for template, pr in (("gh event listen", "5"), ("", "5"), ("gh event listen --pr {pr}", "5; rm")):
            with self.assertRaises(ValueError):
                relay.command_for(template, pr)


if __name__ == "__main__":
    unittest.main()
