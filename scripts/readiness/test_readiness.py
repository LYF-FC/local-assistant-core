"""Tests for the readiness helpers. No model, container, download or real Ollama server: a loopback stand-in only."""

import json
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import preflight
import smoke_model


class StandIn(BaseHTTPRequestHandler):
    """Answers the few Ollama calls the smoke test makes. Not a model."""

    calls = []
    remote = False

    def log_message(self, *args):
        pass

    def send(self, body):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.calls.append(self.path)
        self.send({"version": "9.9.9"} if self.path == "/api/version" else {"models": [{"name": "stand:in", "digest": "d" * 64}]})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.calls.append(self.path)
        if self.path == "/api/show":
            return self.send({"details": {"quantization_level": "Q0"}, "template": "t", **({"remote_host": "x"} if self.remote else {})})
        if self.path == "/api/chat":
            lines = [{"message": {"content": '{"ready": true}'}}, {"done": True, "eval_count": 5, "eval_duration": 10**9, "prompt_eval_count": 9}]
            return self.send("".join(json.dumps(x) + "\n" for x in lines).encode())
        self.send({})


class Smoke(unittest.TestCase):
    def setUp(self):
        StandIn.calls, StandIn.remote = [], False
        server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.profile = {"backend": "ollama", "model": "stand:in", "url": f"http://127.0.0.1:{server.server_port}"}

    def test_identity_check_loads_nothing(self):
        report = smoke_model.smoke(self.profile, check_only=True)
        self.assertEqual((report["loaded"], report["runtime"]["version"]), (False, "9.9.9"))
        self.assertNotIn("/api/chat", StandIn.calls)

    def test_the_profile_context_is_used(self):
        report = smoke_model.smoke({**self.profile, "options": {"num_ctx": 8192}}, check_only=False)
        self.assertEqual(report["metrics"]["loaded_context"], 8192)

    def test_a_thinking_model_gets_room_to_answer(self):
        report = smoke_model.smoke({**self.profile, "options": {"num_predict": 16}}, check_only=False)
        self.assertEqual(report["metrics"]["num_predict"], 1024)
        report = smoke_model.smoke(self.profile, check_only=False, max_tokens=3000)
        self.assertEqual(report["metrics"]["num_predict"], 3000)

    def test_first_run_says_when_it_reuses_an_existing_env_file(self):
        text = (ROOT / "scripts" / "first-run.sh").read_text()
        self.assertIn("REUSING the existing .env", text)

    def test_one_generation_is_reported_and_the_model_is_unloaded(self):
        report = smoke_model.smoke(self.profile, check_only=False)
        self.assertTrue(report["answered"] and report["model"]["digest_unchanged"])
        self.assertEqual(report["metrics"]["output_tokens_per_s"], 5.0)
        self.assertEqual(StandIn.calls[-1], "/api/generate")  # keep_alive 0

    def test_remote_cloud_absent_and_off_machine_models_are_refused(self):
        StandIn.remote = True
        with self.assertRaises(smoke_model.cobrain.Refused):
            smoke_model.smoke(self.profile, check_only=True)
        StandIn.remote = False
        for change in ({"model": "absent:tag"}, {"model": "big:cloud"}, {"url": "http://example.invalid:11434"}):
            with self.assertRaises(smoke_model.cobrain.Refused, msg=change):
                smoke_model.smoke({**self.profile, **change}, check_only=True)

    def test_the_example_profile_must_be_edited_before_use(self):
        with self.assertRaises(smoke_model.cobrain.Refused):
            smoke_model.load_profile(HERE / "profiles" / "example.profile.json")


class Preflight(unittest.TestCase):
    def test_version_matching(self):
        self.assertTrue(preflight.matches("22.9.1", "22"))
        self.assertFalse(preflight.matches("0.11.7", "0.13.4"))
        self.assertFalse(preflight.matches(None, "22"))

    def test_inference_needs_a_server_and_cloud_switched_off(self):
        answers = {"/api/version": {"version": "0.40.19"}, "/api/tags": {"models": []}}
        with tempfile.TemporaryDirectory() as home:
            levels = {r["name"]: r["level"] for r in preflight.check_inference(home, answers.__getitem__, lambda: ["127.0.0.1"])}
            self.assertEqual((levels["ollama"], levels["ollama cloud"]), ("PASS", "FAIL"))
            (Path(home) / ".ollama").mkdir()
            (Path(home) / ".ollama" / "server.json").write_text('{"disable_ollama_cloud": true}')
            self.assertTrue(all(r["level"] == "PASS" for r in preflight.check_inference(home, answers.__getitem__, lambda: ["127.0.0.1", "[::1]"])))

        def down(path):
            raise OSError

        self.assertEqual([r["level"] for r in preflight.check_inference("/nonexistent", down)], ["FAIL"])

    def test_a_server_open_to_the_network_or_unverifiable_fails(self):
        answers = {"/api/version": {"version": "0.40.19"}, "/api/tags": {"models": []}}
        for addresses in (["*"], ["0.0.0.0"], ["127.0.0.1", "192.168.1.5"], []):
            rows = preflight.check_inference("/nonexistent", answers.__getitem__, lambda: addresses)
            self.assertEqual(next(r for r in rows if r["name"] == "ollama network")["level"], "FAIL", addresses)
        with mock.patch.object(preflight, "output", lambda *c: "p1\nf4\nn127.0.0.1:11434\nf5\nn*:11434"):
            self.assertEqual(preflight.listening_addresses(), ["127.0.0.1", "*"])

    def test_downloads_are_confined_to_setup_and_python_is_pinned(self):
        text = (HERE / "dev.sh").read_text()
        self.assertIn("export UV_PYTHON_DOWNLOADS=never", text)
        self.assertIn('uv sync --locked --extra dev --python "$PY" --no-python-downloads', text)
        self.assertEqual(text.count("uv sync"), 1)
        self.assertNotIn("uv run --locked", text)  # a bare `uv run` would sync, and so download

    def test_a_missing_python_can_be_provided_by_uv_without_a_download(self):
        def fake(*command):
            if command[:3] == ("uv", "python", "find"):
                self.assertIn("--no-python-downloads", command)
                return "managed-python"
            return {"python3.12": None, "managed-python": "Python 3.12.9"}.get(command[0], "1.0.0")

        with mock.patch.object(preflight, "output", fake):
            python = next(r for r in preflight.check_tools() if r["name"] == "python")
        self.assertEqual((python["level"], python["detail"]), ("PASS", "3.12.9"))

    def test_preflight_only_reads(self):
        seen = []
        real = subprocess.run

        def spy(command, **kwargs):
            seen.append(list(command))
            return real(["true"], **kwargs)

        with mock.patch.object(preflight.subprocess, "run", spy), mock.patch.object(preflight, "local_json", lambda p: {}):
            preflight.run("dev")
        banned = {"pull", "run", "up", "start", "stop", "rm", "install", "sync", "ci", "build", "prune", "create"}
        for command in seen:
            self.assertFalse(banned & set(command[1:3]), command)


class Portability(unittest.TestCase):
    def test_no_machine_specific_paths_in_scripts_or_guide(self):
        files = [p for folder in (HERE, ROOT / "scripts" / "cobrain") for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        files.append(ROOT / "docs" / "MAC_MINI_READINESS.md")
        personal = re.compile(r"/Users/[A-Za-z]|/home/[a-z]|/private/tmp|/Volumes/")
        for path in files:
            if path.name != Path(__file__).name:
                self.assertIsNone(personal.search(path.read_text()), path.name)

    def test_the_entry_script_has_no_destructive_or_publishing_command(self):
        code = "\n".join(line for line in (HERE / "dev.sh").read_text().splitlines() if not line.lstrip().startswith("#"))
        for pattern in (r"\brm\b", r"prune", r"down -v", r"\bgit push\b", r"ollama (rm|pull)", r"docker (rm|rmi|volume)"):
            self.assertIsNone(re.search(pattern, code), pattern)

    def test_what_macos_does_not_run_is_listed_exists_and_never_reads_as_a_pass(self):
        listed = [line for line in (HERE / "macos-not-run.txt").read_text().splitlines() if line and not line.startswith("#")]
        self.assertTrue(listed)
        for item in listed:
            path, _, test = item.partition("::")
            source = (ROOT / "backend" / path).read_text()
            if test:
                self.assertIn(f"def {test}(", source)
        text = (HERE / "dev.sh").read_text()
        self.assertIn("NOT RUN on macOS", text)
        self.assertIn("RESULT: INCOMPLETE", text)
        self.assertIn("exit 3", text)

    def test_the_required_ci_job_and_make_check_run_both_test_files(self):
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        scope_job = workflow[workflow.index("\n  scope:") : workflow.index("\n  backend:")]
        for name in ("scripts/cobrain/test_cobrain.py", "scripts/readiness/test_readiness.py"):
            self.assertIn(name, scope_job)  # `scope` always runs and the final gate requires it
            self.assertIn(name, (ROOT / "Makefile").read_text())

    def test_usage_is_shown_for_unknown_steps(self):
        done = subprocess.run(["bash", str(HERE / "dev.sh"), "wipe"], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
