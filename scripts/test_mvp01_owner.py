"""Safeguard tests for scripts/mvp01-owner.sh (spec 076) with a fake `docker`; no Docker, network or data.

The script is copied into a temporary repository-shaped directory so the real `.local` state is never
touched. The fake docker records every call, answers the few queries the script makes and fails the test if
any removal-style call appears outside the exact, confirmed reset.
"""

import json
import os
import shutil
import socket
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROJECT = "local-assistant-core-mvp01-owner"
SHIM = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_DOCKER_LOG"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
a = sys.argv[1:]
if os.environ.get("FAKE_ENV_LOG"):
    with open(os.environ["FAKE_ENV_LOG"], "a") as log:
        seen = {k: v for k, v in os.environ.items() if k.startswith(("BUTLER_", "COMPOSE_"))}
        log.write(json.dumps({"args": a, "env": seen}) + "\\n")
    if a[:1] == ["compose"] and "cp" in a:
        open(a[-1], "w").close()
if a[:1] == ["info"]:
    sys.exit(0)
if a[:2] == ["network", "ls"]:
    print("\\n".join(n["Id"] for n in json.loads(os.environ.get("FAKE_NETWORKS", "[]"))))
elif a[:2] == ["network", "inspect"]:
    print(os.environ.get("FAKE_NETWORKS", "[]"))
elif a[:2] == ["volume", "ls"]:
    print(os.environ.get("FAKE_VOLUMES", ""))
elif a[:1] == ["ps"]:
    print(os.environ.get("FAKE_CONTAINERS", ""))
elif a[:1] == ["compose"]:
    if "config" in a:
        print(os.environ.get("FAKE_CONFIG", ""))
    if "run" in a and os.environ.get("FAKE_RUN_OUT"):
        print(os.environ["FAKE_RUN_OUT"])
    if "stop" in a and os.environ.get("FAKE_STOP_FAILS") == "1":
        sys.exit(1)
    if "up" in a and os.environ.get("FAKE_UP_FAILS") == "1":
        sys.exit(1)
    # The answer model uses `network_mode: service:api`: restarting both at once fails on a real daemon, because the
    # model cannot join the network namespace of the api container while that container is down.
    if "restart" in a and "api" in a[a.index("restart"):] and "synthetic_answer_model" in a[a.index("restart"):]:
        print("Error response from daemon: cannot join network namespace of a non running container", file=sys.stderr)
        sys.exit(1)
    if "ps" in a and "-q" in a:
        print(os.environ.get("FAKE_RUNNING", ""))
sys.exit(0)
"""
REMOVAL = ("prune", " rm ", "rmi", " kill", " stop", "volume rm", "network rm", "system ")


class OwnerScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "scripts" / "mvp01-owner-fixtures").mkdir(parents=True)
        shutil.copy(REPO / "scripts" / "mvp01-owner.sh", self.tmp / "scripts")
        for fixture in ("invoice.eml", "invoice-002.eml", "invoice-pdf.eml", "invoice-scan.eml", "invoice-pdf-offline.eml"):
            shutil.copy(REPO / "scripts" / "mvp01-owner-fixtures" / fixture, self.tmp / "scripts" / "mvp01-owner-fixtures")
        (self.tmp / "bin").mkdir()
        docker = self.tmp / "bin" / "docker"
        docker.write_text(SHIM)
        docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
        # An isolated throwaway repository: the script only reads its revision; the real repository is never used.
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True, capture_output=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "synthetic"], cwd=self.tmp, check=True, capture_output=True)
        self.log = self.tmp / "docker.log"
        self.log.write_text("")
        self.state = self.tmp / ".local" / "mvp01-owner"

    def require_free_ports(self):
        # Preflight checks the real loopback ports before the (faked) Docker networks; a running rehearsal on this
        # host legitimately holds them, so those cases are skipped rather than disturbed.
        for port in (18081, 18444):
            with socket.socket() as probe:
                probe.settimeout(1)
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    self.skipTest(f"loopback port {port} is in use on this host")

    def run_script(self, *args, extra=None, stdin=subprocess.DEVNULL):
        env = {
            "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "FAKE_DOCKER_LOG": str(self.log),
            **(extra or {}),
        }
        return subprocess.run(
            ["bash", str(self.tmp / "scripts" / "mvp01-owner.sh"), *args],
            capture_output=True, text=True, env=env, stdin=stdin, timeout=60, check=False,
        )

    def calls(self):
        return self.log.read_text().splitlines()

    def assert_nothing_removed(self):
        for call in self.calls():
            self.assertFalse(any(word in f" {call} " for word in REMOVAL), call)

    def config(self, **changes):
        self.state.mkdir(parents=True, mode=0o700)
        values = {
            "BUTLER_ENV": "test", "BUTLER_POSTGRES_DB": "butler_test_mvp01_owner", "BUTLER_POSTGRES_USER": "butler",
            "BUTLER_POSTGRES_PASSWORD": "a" * 64, "BUTLER_RUNTIME_PASSWORD": "b" * 64, "BUTLER_HTTP_PORT": "18081",
            "BUTLER_HTTPS_PORT": "18444", "BUTLER_AUTH_ORIGIN": "https://localhost:18444",
            "BUTLER_SPEECH_ENABLED": "false", "BUTLER_MVP01_MARKER": "synthetic-rehearsal-0123456789abcdef",
        }
        values.update(changes)
        env = self.state / "mvp01-owner.env"
        env.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
        env.chmod(0o600)

    def network(self, name, subnet, project=None):
        return json.dumps([{"Id": "n1", "Name": name, "Labels": {"com.docker.compose.project": project} if project else {}, "IPAM": {"Config": [{"Subnet": subnet}]}}])

    def test_subnet_collision_is_refused_naming_the_environment_and_stopping_nothing(self):
        self.require_free_ports()
        result = self.run_script("start", extra={"FAKE_NETWORKS": self.network("butler-poc_app", "172.29.243.0/28", "butler-poc")})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("butler-poc_app", result.stderr)
        self.assertIn("butler-poc", result.stderr)
        self.assertIn("Nothing was stopped or removed", result.stderr)
        self.assertIn("WITHOUT -v", result.stderr)
        self.assertIn("docker compose -p butler-poc down", result.stderr)
        self.assert_nothing_removed()
        self.assertFalse(any(" up " in f" {c} " for c in self.calls()))

    def test_overlapping_larger_foreign_network_is_also_refused(self):
        self.require_free_ports()
        result = self.run_script("start", extra={"FAKE_NETWORKS": self.network("vpn", "172.29.0.0/16")})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("vpn", result.stderr)

    def test_unrelated_subnet_passes_preflight_and_reaches_the_build(self):
        self.require_free_ports()
        result = self.run_script("start", extra={"FAKE_NETWORKS": self.network("other", "172.29.244.0/28", "other"), "FAKE_UP_FAILS": "1"})
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(any("compose" in c and " up -d --build" in c for c in self.calls()), self.calls())
        self.assertTrue(any(f"-p {PROJECT}" in c for c in self.calls() if "compose" in c))
        self.assert_nothing_removed()

    def test_busy_loopback_port_is_refused(self):
        sock = socket.socket()
        try:
            sock.bind(("127.0.0.1", 18081))
        except OSError:
            self.skipTest("loopback port 18081 is already in use on this host")
        sock.listen(1)
        try:
            result = self.run_script("start")
        finally:
            sock.close()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("18081", result.stderr)
        self.assertIn("nothing was stopped", result.stderr)
        self.assert_nothing_removed()

    def test_existing_volumes_without_generated_config_are_not_adopted(self):
        result = self.run_script("start", extra={"FAKE_VOLUMES": f"{PROJECT}_postgres_data"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("reset", result.stderr)
        self.assertFalse((self.state / "mvp01-owner.env").exists())

    def test_generated_config_has_private_mode_distinct_secrets_and_exact_names(self):
        self.run_script("start", extra={"FAKE_UP_FAILS": "1"})
        env = self.state / "mvp01-owner.env"
        self.assertEqual(stat.S_IMODE(env.stat().st_mode), 0o600)
        values = dict(line.split("=", 1) for line in env.read_text().splitlines())
        self.assertEqual(values["BUTLER_POSTGRES_DB"], "butler_test_mvp01_owner")
        self.assertEqual(values["BUTLER_AUTH_ORIGIN"], "https://localhost:18444")
        self.assertNotEqual(values["BUTLER_POSTGRES_PASSWORD"], values["BUTLER_RUNTIME_PASSWORD"])
        self.assertGreaterEqual(len(values["BUTLER_POSTGRES_PASSWORD"]), 32)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)

    def test_tampered_config_is_refused(self):
        for key, value in (("BUTLER_POSTGRES_DB", "butler"), ("BUTLER_HTTPS_PORT", "8443"), ("BUTLER_ENV", "development"), ("BUTLER_MVP01_MARKER", "x")):
            with self.subTest(key=key):
                shutil.rmtree(self.state, ignore_errors=True)
                self.config(**{key: value})
                result = self.run_script("stop")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any(" down" in c for c in self.calls()))

    def test_reset_without_config_or_confirmation_deletes_nothing(self):
        result = self.run_script("reset")
        self.assertNotEqual(result.returncode, 0)
        self.config()
        for extra in ({}, {"BUTLER_MVP01_RESET_CONFIRM": "local-assistant-core-dev"}, {"BUTLER_MVP01_RESET_CONFIRM": PROJECT + "-x"}):
            result = self.run_script("reset", extra=extra)
            self.assertNotEqual(result.returncode, 0, extra)
            self.assertTrue(self.state.exists())
        self.assertFalse(any(" down" in c for c in self.calls()))
        self.assert_nothing_removed()

    def test_reset_refuses_a_volume_outside_the_project_prefix(self):
        self.config()
        result = self.run_script("reset", extra={"FAKE_VOLUMES": "someone_else_data", "BUTLER_MVP01_RESET_CONFIRM": PROJECT})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not prefixed", result.stderr)
        self.assertFalse(any(" down" in c for c in self.calls()))

    def test_confirmed_reset_removes_only_the_named_project_and_its_local_state(self):
        self.config()
        result = self.run_script("reset", extra={"FAKE_VOLUMES": f"{PROJECT}_postgres_data\n{PROJECT}_synthetic_filing", "BUTLER_MVP01_RESET_CONFIRM": PROJECT})
        self.assertEqual(result.returncode, 0, result.stderr)
        downs = [c for c in self.calls() if " down" in c]
        self.assertEqual(len(downs), 1)
        self.assertIn(f"-p {PROJECT}", downs[0])
        self.assertIn("down -v --remove-orphans", downs[0])
        for call in self.calls():
            self.assertFalse(any(word in f" {call} " for word in ("prune", "rmi", "volume rm", "network rm", "system ")), call)
        self.assertFalse(self.state.exists())

    def test_start_refusal_for_orphaned_volumes_is_recoverable_by_a_confirmed_reset(self):
        volumes = f"{PROJECT}_postgres_data\n{PROJECT}_synthetic_filing"
        refused = self.run_script("start", extra={"FAKE_VOLUMES": volumes})
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("reset", refused.stderr)
        self.assertIn("ANOTHER checkout", refused.stderr)
        self.assertFalse(self.state.joinpath("mvp01-owner.env").exists())
        # The exact recovery the message promises: reset works without the generated config...
        wrong = self.run_script("reset", extra={"FAKE_VOLUMES": volumes, "BUTLER_MVP01_RESET_CONFIRM": "nope"})
        self.assertNotEqual(wrong.returncode, 0)
        self.assertFalse(any(" down" in c for c in self.calls()))
        done = self.run_script("reset", extra={"FAKE_VOLUMES": volumes, "BUTLER_MVP01_RESET_CONFIRM": PROJECT})
        self.assertEqual(done.returncode, 0, done.stderr)
        downs = [c for c in self.calls() if " down" in c]
        self.assertEqual(len(downs), 1)
        # ...and only for the exact project, scoped by name, with no other removal-style call.
        self.assertIn(f"-p {PROJECT}", downs[0])
        self.assertIn("down -v --remove-orphans", downs[0])
        self.assertIn("--env-file /dev/null", downs[0])
        for call in self.calls():
            self.assertFalse(any(word in f" {call} " for word in ("prune", "rmi", "volume rm", "network rm", "system ")), call)
        self.assertFalse(self.state.exists())

    def test_reset_without_config_refuses_foreign_volumes_and_empty_environments(self):
        empty = self.run_script("reset", extra={"BUTLER_MVP01_RESET_CONFIRM": PROJECT})
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("nothing to reset", empty.stderr)
        foreign = self.run_script("reset", extra={"FAKE_VOLUMES": "butler-poc_postgres_data", "BUTLER_MVP01_RESET_CONFIRM": PROJECT})
        self.assertNotEqual(foreign.returncode, 0)
        self.assertIn("not prefixed", foreign.stderr)
        self.assertFalse(any(" down" in c for c in self.calls()))

    def ledger_controls(self):
        return [c for c in self.calls() if "synthetic_ledger control" in c]

    def test_outage_on_composes_only_existing_controls_and_off_removes_them(self):
        self.config()
        on = self.run_script("outage", "on", extra={"FAKE_RUNNING": "caddy"})
        self.assertEqual(on.returncode, 0, on.stderr)
        self.assertTrue((self.state / "outage.on").exists())
        self.assertEqual(len(self.ledger_controls()), 2)
        self.assertTrue(any("lookup-unavailable on" in c for c in self.ledger_controls()))
        self.assertTrue(any("timeout-before-effect on" in c for c in self.ledger_controls()))
        self.assertTrue(any(" stop synthetic_answer_model" in c for c in self.calls()))
        self.assertIn("SIMULATED", on.stdout)
        off = self.run_script("outage", "off", extra={"FAKE_RUNNING": "caddy"})
        self.assertEqual(off.returncode, 0, off.stderr)
        self.assertFalse((self.state / "outage.on").exists())
        self.assertTrue(any("lookup-unavailable off" in c for c in self.ledger_controls()))
        self.assertTrue(any(" start synthetic_answer_model" in c for c in self.calls()))
        self.assert_nothing_removed_except_the_model_stop()

    def test_outage_on_that_fails_part_way_is_undone_and_never_left_half_applied(self):
        self.config()
        result = self.run_script("outage", "on", extra={"FAKE_RUNNING": "caddy", "FAKE_STOP_FAILS": "1"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("undone", result.stderr)
        self.assertFalse((self.state / "outage.on").exists())
        controls = self.ledger_controls()
        self.assertTrue(any("lookup-unavailable off" in c for c in controls))
        self.assertTrue(any("timeout-before-effect off" in c for c in controls))
        self.assertTrue(any(" start synthetic_answer_model" in c for c in self.calls()))

    def assert_nothing_removed_except_the_model_stop(self):
        for call in self.calls():
            if " stop synthetic_answer_model" in call:
                continue
            self.assertFalse(any(word in f" {call} " for word in REMOVAL), call)

    def test_outage_needs_a_running_stack_and_a_valid_argument(self):
        self.config()
        self.assertNotEqual(self.run_script("outage", "on").returncode, 0)  # not running
        self.assertFalse((self.state / "outage.on").exists())
        bad = self.run_script("outage", "sideways", extra={"FAKE_RUNNING": "caddy"})
        self.assertNotEqual(bad.returncode, 0)
        self.assertEqual(self.ledger_controls(), [])

    def test_a_restart_keeps_the_answer_model_stopped_while_the_outage_flag_is_set(self):
        self.config()
        self.state.joinpath("outage.on").write_text("")
        curl = self.tmp / "bin" / "curl"  # the TLS check itself is covered live; here only the sequencing matters
        curl.write_text("#!/bin/sh\nexit 0\n")
        curl.chmod(curl.stat().st_mode | stat.S_IEXEC)
        result = self.run_script("restart", "--kill", extra={"FAKE_RUNNING": "caddy"})
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls()
        last_up = max(i for i, c in enumerate(calls) if " up -d" in c)
        self.assertTrue(any(" stop synthetic_answer_model" in c for c in calls[last_up:]), calls)
        self.assertIn("outage is still ON", result.stdout)

    def start_curl_stub(self):
        curl = self.tmp / "bin" / "curl"
        curl.write_text("#!/bin/sh\nexit 0\n")
        curl.chmod(curl.stat().st_mode | stat.S_IEXEC)

    def test_the_pdf_overlay_is_composed_and_the_pdf_worker_is_in_both_restart_modes(self):
        self.config()
        self.start_curl_stub()
        for mode in ("--kill", ""):
            self.log.write_text("")
            args = ("restart", mode) if mode else ("restart",)
            result = self.run_script(*args, extra={"FAKE_RUNNING": "caddy"})
            self.assertEqual(result.returncode, 0, result.stderr)
            composed = [c for c in self.calls() if c.startswith("compose")]
            self.assertTrue(composed and all("infra/core/pdf-ingestion.override.yml" in c for c in composed), composed)
            word = "kill -s SIGKILL" if mode else "restart"
            self.assertTrue(any(word in c and " pdf_worker" in c for c in self.calls()), self.calls())

    def test_a_plain_restart_brings_the_api_back_before_the_answer_model_rejoins_its_network(self):
        for outage in (False, True):
            with self.subTest(outage=outage):
                if not self.state.exists():
                    self.config()
                    self.start_curl_stub()
                if outage:
                    self.state.joinpath("outage.on").write_text("")
                self.log.write_text("")
                result = self.run_script("restart", extra={"FAKE_RUNNING": "caddy"})
                self.assertEqual(result.returncode, 0, result.stderr)
                calls = self.calls()
                stop = next(i for i, c in enumerate(calls) if c.endswith(" stop synthetic_answer_model"))
                restart = next(i for i, c in enumerate(calls) if " restart " in c)
                up = next(i for i, c in enumerate(calls) if " up -d --wait" in c and i > restart)
                self.assertLess(stop, restart, calls)
                self.assertNotIn("synthetic_answer_model", calls[restart].split(" restart ", 1)[1])
                for service in ("api", "web", "caddy", "reminder_worker", "filing_worker", "pdf_worker"):
                    self.assertIn(service, calls[restart].split(" restart ", 1)[1].split())
                # `up` starts every service in dependency order, so the model joins only once the api is healthy.
                self.assertTrue(calls[up].endswith(" up -d --wait --wait-timeout 300"), calls[up])
                stopped_after_up = any(c.endswith(" stop synthetic_answer_model") for c in calls[up:])
                self.assertEqual(stopped_after_up, outage, calls)

    def test_the_stopped_flag_is_reapplied_after_start_and_rebuild_too(self):
        self.require_free_ports()
        self.config()
        self.start_curl_stub()
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(self.tmp / "k.pem"), "-out", str(self.state / "butler-mvp01-dev-root.crt"), "-days", "1", "-subj", "/CN=synthetic"],
            check=True, capture_output=True,
        )
        shutil.copy(REPO / "scripts" / "mvp01-owner-fixtures.py", self.tmp / "scripts")
        self.state.joinpath("pdf-worker.stopped").write_text("")
        seeded = "owner=exists peer=exists agenda_tasks=2 calendar_sources=1"
        for command in ("start", "rebuild"):
            self.log.write_text("")
            result = self.run_script(command, extra={"FAKE_NETWORKS": "[]", "FAKE_RUN_OUT": seeded, "BUTLER_MVP01_OWNER_PASSWORD": "synthetic-owner-pass-0123"})
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout[-400:])
            calls = self.calls()
            last_up = max(i for i, c in enumerate(calls) if " up -d" in c)
            self.assertTrue(any(" stop pdf_worker" in c for c in calls[last_up:]), (command, calls))
            self.assertIn("pdf_worker", " ".join(calls))

    def test_pdf_worker_stop_and_start_use_a_flag_that_keeps_it_stopped_across_restart(self):
        self.config()
        self.start_curl_stub()
        stop = self.run_script("pdf-worker", "stop", extra={"FAKE_RUNNING": "caddy"})
        self.assertEqual(stop.returncode, 0, stop.stderr)
        self.assertTrue((self.state / "pdf-worker.stopped").exists())
        self.assertTrue(any(" stop pdf_worker" in c for c in self.calls()))
        self.log.write_text("")
        restart = self.run_script("restart", "--kill", extra={"FAKE_RUNNING": "caddy"})
        self.assertEqual(restart.returncode, 0, restart.stderr)
        calls = self.calls()
        last_up = max(i for i, c in enumerate(calls) if " up -d" in c)
        self.assertTrue(any(" stop pdf_worker" in c for c in calls[last_up:]), calls)
        self.assertIn("PDF worker is still STOPPED", restart.stdout)
        status = self.run_script("status", extra={"FAKE_RUNNING": "caddy"})
        self.assertIn("pdf worker  : STOPPED by you", status.stdout)
        self.assertIn("not verified confinement", (REPO / "scripts" / "mvp01-owner.sh").read_text())
        start = self.run_script("pdf-worker", "start", extra={"FAKE_RUNNING": "caddy"})
        self.assertEqual(start.returncode, 0, start.stderr)
        self.assertFalse((self.state / "pdf-worker.stopped").exists())
        self.assertTrue(any(" up -d --wait --wait-timeout 120 pdf_worker" in c for c in self.calls()))
        for call in self.calls():
            self.assertFalse(any(word in f" {call} " for word in ("prune", " rm ", "rmi", "volume rm", "network rm", "system ", " down ")), call)

    def test_pdf_worker_commands_refuse_without_a_running_stack_or_with_bad_input_and_roll_back(self):
        self.config()
        self.assertNotEqual(self.run_script("pdf-worker", "stop").returncode, 0)  # not running
        self.assertFalse((self.state / "pdf-worker.stopped").exists())
        bad = self.run_script("pdf-worker", "explode", extra={"FAKE_RUNNING": "caddy"})
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("usage: pdf-worker stop|start", bad.stderr)
        failed = self.run_script("pdf-worker", "stop", extra={"FAKE_RUNNING": "caddy", "FAKE_STOP_FAILS": "1"})
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse((self.state / "pdf-worker.stopped").exists())
        self.assertIn("nothing was changed", failed.stderr)
        again = self.run_script("pdf-worker", "stop", extra={"FAKE_RUNNING": "caddy"})
        self.assertEqual(again.returncode, 0)
        self.assertEqual(self.run_script("pdf-worker", "stop", extra={"FAKE_RUNNING": "caddy"}).returncode, 0)  # idempotent
        failed_start = self.run_script("pdf-worker", "start", extra={"FAKE_RUNNING": "caddy", "FAKE_UP_FAILS": "1"})
        self.assertNotEqual(failed_start.returncode, 0)
        self.assertTrue((self.state / "pdf-worker.stopped").exists())  # still stopped after a failed start

    def test_paper_fixtures_match_their_generator_and_published_checksums(self):
        import hashlib
        import importlib.util

        folder = REPO / "scripts" / "mvp01-owner-fixtures"
        spec = importlib.util.spec_from_file_location("paper_fixtures", folder / "paper_fixtures.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        text = (REPO / "scripts" / "mvp01-owner.sh").read_text()
        for name, variable in (("invoice-pdf.eml", "EXPECTED_SHA_PDF"), ("invoice-scan.eml", "EXPECTED_SHA_SCAN"), ("invoice-pdf-offline.eml", "EXPECTED_SHA_PDF_OFFLINE")):
            data = (folder / name).read_bytes()
            self.assertEqual(data, module.build(name)[1], name)  # deterministic: no timestamps, no host fonts
            self.assertIn(f'{variable}="{hashlib.sha256(data).hexdigest()}"', text)
            self.assertLessEqual(len(module.build(name)[0]), 128 * 1024)  # the document original limit
        ids = [module.FIXTURES[n]["message_id"] for n in module.FIXTURES]
        numbers = [module.FIXTURES[n]["number"] for n in module.FIXTURES]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(len(set(numbers)), 3)
        self.assertFalse(set(numbers) & {"MVP01-2026-001", "MVP01-2026-002"})
        self.assertNotIn(b"%JavaScript", b"".join(module.build(n)[0] for n in module.FIXTURES))

    def test_a_paper_fixture_checksum_mismatch_refuses_before_any_build(self):
        self.config()
        (self.tmp / "scripts" / "mvp01-owner-fixtures" / "invoice-scan.eml").write_bytes(b"tampered")
        result = self.run_script("start", extra={"FAKE_NETWORKS": "[]"})
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(" up -d" in c for c in self.calls()))

    def test_second_fixture_checksum_is_published_and_matches_the_file(self):
        import hashlib

        data = (REPO / "scripts" / "mvp01-owner-fixtures" / "invoice-002.eml").read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        text = (REPO / "scripts" / "mvp01-owner.sh").read_text()
        self.assertIn(f'EXPECTED_SHA2="{digest}"', text)
        self.assertIn(b"Message-ID: <mvp01-outage-002@example.invalid>", data)
        self.assertIn(b"invoice-MVP01-2026-002.txt", data)

    def test_scenario_and_usage_reject_unknown_input(self):
        self.assertEqual(self.run_script().returncode, 2)
        self.assertEqual(self.run_script("explode").returncode, 2)
        self.config()
        result = self.run_script("scenario", "wipe-everything", extra={"FAKE_RUNNING": "abc"})
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any("exec" in c for c in self.calls()))


class DraftCheckerHelperTests(unittest.TestCase):
    """Spec 083 pure helpers; no server, Docker or model."""

    def setUp(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("owner_check", REPO / "scripts" / "mvp01-owner-check.py")
        self.checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.checker)
        self.document = {"id": "d", "scope": "member_a_private", "revision": 2, "sha256": "s", "content_text": "Issuer: Synthetic\nTotal: 83.60"}
        candidate = {"value": "83.60", "evidence": {"line": 2, "quote": "Total: 83.60"}}
        self.receipt = {"review_revision": 1, "review": {"data": {"candidates": {"total": [candidate]}}}}

    def answer(self, status="drafted", **changes):
        suggestions = {"total": {"value": "83.60", "line": 2, "quote": "Total: 83.60"}} if status == "drafted" else {}
        return {"schema_version": 1, "document_id": "d", "scope": "member_a_private", "source_revision": 2, "source_sha256": "s", "review_revision": 1, "execution_allowed": False, "status": status, "model_invoked": status != "disabled", "suggestions": suggestions, **changes}

    def problems(self, answer):
        return self.checker.draft_problems(answer, self.document, self.receipt)

    def test_only_a_drafted_state_counts_as_a_draft(self):
        expected = {"drafted": "DRAFTED", "disabled": "BLOCKED", "unavailable": "BLOCKED", "abstained": "NO-DRAFT", "invalid": "NO-DRAFT", "no_candidates": None, None: None}
        self.assertEqual({s: self.checker.draft_outcome(s) for s in expected}, expected)

    def test_every_returned_state_is_accepted_when_bound(self):
        for status in ("drafted", "disabled", "unavailable", "abstained", "invalid"):
            self.assertEqual(self.problems(self.answer(status)), [], status)

    def test_wrong_binding_or_execution_authority_is_reported(self):
        for key, value in (("document_id", "x"), ("scope", "household_shared"), ("source_revision", 1), ("source_sha256", "x"), ("review_revision", 2), ("execution_allowed", True)):
            self.assertIn(key, self.problems(self.answer(**{key: value})))

    def test_suggestions_must_be_butlers_own_evidence_and_only_on_drafted(self):
        for value, line, quote in (("99.00", 2, "Total: 83.60"), ("83.60", 1, "Total: 83.60"), ("83.60", 2, "Total: 99.00"), ("83.60", None, "Total: 83.60")):
            item = {"value": value, "line": line, "quote": quote}
            self.assertIn("suggestion:total", self.problems(self.answer(suggestions={"total": item})))
        self.assertIn("suggestion:issuer", self.problems(self.answer(suggestions={"issuer": {"value": "x", "line": 1, "quote": "x"}})))
        self.assertIn("suggestions", self.problems(self.answer("unavailable", suggestions=self.answer()["suggestions"])))
        self.assertIn("suggestions", self.problems(self.answer(suggestions={})))
        self.assertIn("model_invoked", self.problems(self.answer("disabled", model_invoked=True)))

    def test_the_fixture_shows_exactly_the_manual_decisions_on_their_lines(self):
        import email

        message = email.message_from_bytes(self.checker.DRAFT_EML.read_bytes())
        attachment = next(p for p in message.walk() if p.get_filename())
        lines = attachment.get_payload(decode=True).decode().splitlines()
        for field, value in self.checker.DRAFT_VALUES.items():
            self.assertTrue(lines[self.checker.DRAFT_LINES[field] - 1].endswith(f": {value}"), field)


if __name__ == "__main__":
    unittest.main()
