"""Logic tests for scripts/answers-host-observe.py against a fake loopback host; no model, Docker or data.

They prove the observer separates waiting, loading and slow generation from the host's reported durations and
keeps its request fixed and synthetic; they say nothing about the real host, which only a run can show.
"""

import importlib.util
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("observe", HERE / "answers-host-observe.py")
observe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observe)

SECOND = 1_000_000_000


class FakeHost(BaseHTTPRequestHandler):
    seen = []
    durations = {"total": 1, "load": 0, "prompt_eval": 0, "eval": 1}
    eval_count = 8
    fail = False

    def log_message(self, *args):
        pass

    def reply(self, body):
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/api/tags":
            return self.reply({"models": [{"name": observe.MODEL}]})
        self.reply({"models": [{"name": observe.MODEL, "context_length": 16384, "size": 1, "size_vram": 1, "expires_at": "t"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeHost.seen.append(body)
        if FakeHost.fail:
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        d = FakeHost.durations
        self.reply({
            "total_duration": d["total"] * SECOND, "load_duration": d["load"] * SECOND,
            "prompt_eval_duration": d["prompt_eval"] * SECOND, "eval_duration": d["eval"] * SECOND,
            "eval_count": FakeHost.eval_count,
        })


class ObserveTests(unittest.TestCase):
    def setUp(self):
        FakeHost.seen, FakeHost.fail = [], False
        FakeHost.durations = {"total": 1, "load": 0, "prompt_eval": 0, "eval": 1}
        FakeHost.eval_count = 8
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeHost)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        observe.HOST = f"http://127.0.0.1:{self.server.server_address[1]}"

    def test_the_request_is_the_fixed_synthetic_one_with_the_stacks_keep_alive(self):
        observe.heartbeat(observe.MODEL, 600)
        sent = FakeHost.seen[0]
        self.assertEqual(sent["messages"], [{"role": "user", "content": observe.PROMPT}])
        self.assertEqual(sent["keep_alive"], 600)
        self.assertEqual(sent["options"], {"temperature": 0, "num_predict": 8, "num_ctx": 16384})
        self.assertIs(sent["think"], False)
        self.assertIs(sent["stream"], False)

    def test_a_quiet_host_reads_as_quiet(self):
        beat = observe.heartbeat(observe.MODEL, 600)
        self.assertEqual((beat["queued"], beat["load"], beat["tokens_per_second"]), (0.0, 0.0, 8.0))
        notes = observe.reading([beat], [observe.read_ps()])
        self.assertTrue(notes[0].startswith("every heartbeat was fast"), notes)

    def test_waiting_behind_other_work_is_a_queue_not_slow_generation(self):
        FakeHost.durations = {"total": 40, "load": 0, "prompt_eval": 0, "eval": 1}
        notes = observe.reading([observe.heartbeat(observe.MODEL, 600)], [observe.read_ps()])
        self.assertTrue(any("behind other generation" in n for n in notes), notes)
        self.assertFalse(any("slow generation" in n for n in notes), notes)

    def test_a_long_load_and_a_slow_generation_are_named_separately(self):
        FakeHost.durations = {"total": 30, "load": 20, "prompt_eval": 0, "eval": 10}
        FakeHost.eval_count = 8
        notes = observe.reading([observe.heartbeat(observe.MODEL, 600)], [observe.read_ps()])
        self.assertTrue(any("loading" in n for n in notes), notes)
        self.assertTrue(any("slow generation" in n for n in notes), notes)

    def test_a_host_error_is_a_stall_with_its_kind(self):
        FakeHost.fail = True
        beat = observe.heartbeat(observe.MODEL, 600)
        self.assertFalse(beat["ok"])
        self.assertTrue(any("host stall" in n for n in observe.reading([beat], [])))

    def test_a_resident_context_other_than_the_relays_is_called_out(self):
        samples = [{"ok": True, "took": 0.01, "models": [{"name": "m", "context_length": 8192, "expires_at": "t"}]}]
        self.assertTrue(any("may reload" in n for n in observe.reading([observe.heartbeat(observe.MODEL, 1)], samples)))

    def test_the_heartbeat_follows_the_selected_context_and_the_reading_agrees(self):
        observe.heartbeat(observe.MODEL, 600, context=65536)
        self.assertEqual(FakeHost.seen[-1]["options"]["num_ctx"], 65536)
        samples = [{"ok": True, "took": 0.01, "models": [{"name": "m", "context_length": 65536, "expires_at": "t"}]}]
        beat = observe.heartbeat(observe.MODEL, 600, context=65536)
        self.assertFalse(any("may reload" in n for n in observe.reading([beat], samples, 65536)))
        self.assertTrue(any("may reload" in n for n in observe.reading([beat], samples)))

    def test_only_the_two_relay_contexts_are_accepted_and_the_choice_is_recorded(self):
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(observe.main(["x", out, "--keep-alive", "600", "--context", "32768"]), 2)
            self.assertEqual(observe.main(["x", out, "--keep-alive", "600", "--context", "65536", "--seconds", "1", "--every", "0"]), 0)
            self.assertEqual(json.loads((Path(out) / "summary.json").read_text())["context"], 65536)

    def test_a_run_writes_its_three_files_and_refuses_the_worktree(self):
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(observe.main(["x", out, "--keep-alive", "600", "--seconds", "1", "--every", "0"]), 0)
            self.assertEqual(sorted(p.name for p in Path(out).iterdir()), ["heartbeat.jsonl", "ps.jsonl", "summary.json"])
        self.assertEqual(observe.main(["x", str(HERE), "--keep-alive", "600", "--seconds", "1"]), 2)
        self.assertEqual(observe.main(["x", "relative", "--keep-alive", "600"]), 2)
        self.assertEqual(observe.main(["x", "/tmp/x"]), 2)


if __name__ == "__main__":
    unittest.main()
