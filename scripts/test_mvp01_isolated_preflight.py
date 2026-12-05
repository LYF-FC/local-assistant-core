"""Synthetic regression cases for scripts/mvp01-isolated-preflight.py; no Docker, network or data.

The rendered configuration below is hand-written in the shape of `compose config --format json`.
It does not show that the real Compose files render to it.
"""

import contextlib
import importlib.util
import io
import json
import os
import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("iso", Path(__file__).resolve().parent / "mvp01-isolated-preflight.py")
iso = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iso)
PROJECT = "local-assistant-core-mvp01-iso-a3"
OWNER = "local-assistant-core-mvp01-owner"
ROOT = Path("/synthetic/repo")


def good_config():
    services = {name: {} for name in iso.SERVICES}
    env = {"BUTLER_ENV": "test", "BUTLER_POSTGRES_DB": "butler_test_mvp01_iso",
           "BUTLER_AUTH_ORIGIN": "https://localhost:28444", "BUTLER_OLLAMA_URL": "http://127.0.0.1:11435"}
    services["api"] = {
        "build": {}, "environment": env, "networks": {"app": None, "data": None},
        "command": ["uvicorn", "app.main:app", "--forwarded-allow-ips", "172.29.244.2"],
    }
    services["caddy"] = {
        "image": "caddy:2", "networks": {"app": {"ipv4_address": "172.29.244.2"}, "edge": None, "ingress": None},
        "ports": [{"host_ip": "127.0.0.1", "published": "28081", "target": 8080},
                  {"host_ip": "127.0.0.1", "published": "28444", "target": 8443}],
        "volumes": [{"type": "bind", "source": str(ROOT / "infra/core/Caddyfile"),
                     "target": "/etc/caddy/Caddyfile", "read_only": True},
                    {"type": "volume", "source": "caddy_data", "target": "/data"}],
    }
    networks = {key: {"name": f"{PROJECT}_{key}", "internal": True} for key in ("app", "data", "edge")}
    networks["app"]["ipam"] = {"config": [{"subnet": "172.29.244.0/28", "ip_range": "172.29.244.8/29"}]}
    networks["ingress"] = {"name": f"{PROJECT}_ingress"}
    return {"name": PROJECT, "services": services, "networks": networks,
            "volumes": {"caddy_data": {"name": f"{PROJECT}_caddy_data"}}}


OWNER_NETWORKS = [{"Name": f"{OWNER}_app", "Labels": {iso.LABEL: OWNER},
                   "IPAM": {"Config": [{"Subnet": "172.29.243.0/28"}]}}]
OWNER_CONTAINERS = [{"Names": f"{OWNER}-api-1", "Labels": f"{iso.LABEL}={OWNER},other=x"}]
OWNER_VOLUMES = [{"Name": f"{OWNER}_postgres_data", "Labels": f"{iso.LABEL}={OWNER}"}]


class IsolatedPreflightTests(unittest.TestCase):
    def run_preflight(self, config=None, project=PROJECT, ports=(28081, 28444), networks=OWNER_NETWORKS,
                      containers=OWNER_CONTAINERS, volumes=OWNER_VOLUMES, busy=lambda port: False):
        return iso.preflight(project, *ports, config or good_config(), networks, containers, volumes,
                             busy=busy, root=ROOT)

    def refused(self, text, **kwargs):
        found = self.run_preflight(**kwargs)
        self.assertTrue(any(text in item for item in found), found)

    def changed(self, text, change):
        config = good_config()
        change(config)
        self.refused(text, config=config)

    def test_separate_project_beside_the_installed_owner_stack_passes(self):
        self.assertEqual(self.run_preflight(), [])

    def test_owner_and_default_names_are_refused(self):
        for name in (OWNER, "local-assistant-core-dev", "butler-poc"):
            self.refused("project name", project=name)

    def test_reserved_equal_privileged_or_busy_ports_are_refused(self):
        for ports in ((18081, 28444), (28081, 18444), (28081, 28081), (80, 28444)):
            self.refused("ports must be", ports=ports)
        self.refused("port 28444 is in use", busy=lambda port: port == 28444)

    def test_existing_candidate_objects_are_never_adopted(self):
        self.refused("candidate volume", volumes=[{"Name": f"{PROJECT}_postgres_data", "Labels": ""}])
        self.refused("candidate container", containers=[{"Names": "x", "Labels": f"{iso.LABEL}={PROJECT}"}])

    def test_subnet_collisions_and_an_empty_capture_are_refused(self):
        foreign = {"Name": "other", "IPAM": {"Config": [{"Subnet": "172.29.0.0/16"}]}}
        self.refused("overlaps existing network other", networks=[foreign])
        self.refused("capture is empty", networks=[])

        def owner_subnet(config):
            config["networks"]["app"]["ipam"]["config"][0] = {"subnet": "172.29.243.0/28", "ip_range": "172.29.243.8/29"}

        self.changed("overlaps the owner stack", owner_subnet)

    def test_a_merged_second_subnet_or_widened_proxy_trust_is_refused(self):
        self.changed("missing or malformed",
                     lambda c: c["networks"]["app"]["ipam"]["config"].append({"subnet": "172.29.243.0/28"}))
        for value in ("*", "172.29.244.0/28", "172.29.243.2"):
            self.changed("trust exactly", lambda c: c["services"]["api"]["command"].__setitem__(-1, value))

    def test_shared_resources_with_the_owner_stack_are_refused(self):
        self.changed("not named inside", lambda c: c["volumes"]["caddy_data"].update(name=f"{OWNER}_caddy_data"))
        self.changed("is external", lambda c: c["volumes"]["caddy_data"].update(external=True))
        self.changed("driver options", lambda c: c["volumes"]["caddy_data"].update(driver_opts={"device": "/x"}))
        self.changed("sets container_name", lambda c: c["services"]["api"].update(container_name="x"))
        self.changed("tags a built image", lambda c: c["services"]["api"].update(image=f"{OWNER}-api"))

    def test_unsafe_mounts_and_exposure_are_refused(self):
        self.changed("bind mount", lambda c: c["services"]["caddy"]["volumes"][0].update(read_only=False))
        socket_mount = {"type": "bind", "source": "/var/run/docker.sock", "target": "/s", "read_only": True}
        self.changed("bind mount", lambda c: c["services"]["web"].update(volumes=[socket_mount]))
        self.changed("candidate ports on 127.0.0.1", lambda c: c["services"]["caddy"]["ports"][0].update(host_ip="0.0.0.0"))
        self.changed("not internal", lambda c: c["services"]["api"]["networks"].update(ingress=None))

    def test_non_synthetic_settings_are_refused(self):
        self.changed("BUTLER_ENV is not test", lambda c: c["services"]["api"]["environment"].update(BUTLER_ENV="production"))
        self.changed("separate butler_test_",
                     lambda c: c["services"]["api"]["environment"].update(BUTLER_POSTGRES_DB=iso.OWNER_DATABASE))
        self.changed("simulated answer model", lambda c: c["services"]["api"]["environment"].update(
            BUTLER_OLLAMA_URL="http://host.docker.internal:11434"))
        self.changed("service set differs", lambda c: c["services"].update(calendar_worker={}))

    def test_unreadable_input_exits_two_without_echoing_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{SECRET-MARKER")
            args = ["--project", PROJECT, "--http-port", "28081", "--https-port", "28444"]
            for name in ("config", "networks", "containers", "volumes"):
                args += [f"--{name}", str(path)]
            out = io.StringIO()
            with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
                self.assertEqual(iso.main(args), 2)
            self.assertNotIn("SECRET-MARKER", out.getvalue())


owner_spec = importlib.util.spec_from_file_location("owner_tests", REPO / "scripts" / "test_mvp01_owner.py")
owner_tests = importlib.util.module_from_spec(owner_spec)
owner_spec.loader.exec_module(owner_tests)


class IsolatedWrapperTests(unittest.TestCase):
    """The operator interface of mvp01-owner.sh with the owner tests' fake `docker`."""

    base = owner_tests.OwnerScriptTests
    run_script, calls, assert_nothing_removed = base.run_script, base.calls, base.assert_nothing_removed

    def setUp(self):
        self.base.setUp(self)
        for name in ("mvp01-isolated-preflight.py", "mvp01-owner-fixtures.py"):
            shutil.copy(REPO / "scripts" / name, self.tmp / "scripts")
        self.run_dir = self.tmp / ".local" / "iso-run"
        self.run_dir.mkdir(parents=True, mode=0o700)
        self.env_file = self.run_dir / "iso.env"
        self.write_env()

    def write_env(self, extra_line="", **changes):
        values = {key: "x" * 32 for key in iso.ENV_KEYS}
        values.update(
            BUTLER_ENV="test", BUTLER_POSTGRES_DB="butler_test_mvp01_iso", BUTLER_RUNTIME_PASSWORD="y" * 32,
            BUTLER_HTTP_PORT="28081", BUTLER_HTTPS_PORT="28444", BUTLER_AUTH_ORIGIN="https://localhost:28444",
            BUTLER_SPEECH_ENABLED="false", BUTLER_MVP01_MARKER="synthetic-rehearsal-0123456789abcdef")
        values.update(changes)
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()) + extra_line)
        self.env_file.chmod(0o600)

    def run_isolated(self, *args, **extra):
        # Needs loopback ports 28081 and 28444 to be free: the wrapper's preflight probes them for real.
        config = json.dumps(good_config()).replace(str(ROOT), str(self.tmp.resolve()))
        return self.run_script(*args, extra={
            "BUTLER_MVP01_ISOLATED_ENV_FILE": str(self.env_file), "BUTLER_MVP01_ISOLATED_PROJECT": PROJECT,
            "FAKE_CONFIG": config, "FAKE_NETWORKS": json.dumps([{"Id": "n1", **OWNER_NETWORKS[0]}]),
            "FAKE_CONTAINERS": json.dumps(OWNER_CONTAINERS[0]), "FAKE_VOLUMES": json.dumps(OWNER_VOLUMES[0]),
            "FAKE_UP_FAILS": "1", **extra})

    def require_free_candidate_ports(self):
        if iso.port_busy(28081) or iso.port_busy(28444):
            self.skipTest("loopback port 28081 or 28444 is in use on this host")

    def assert_refused_without_docker(self, result):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("REFUSE", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_either_variable_alone_is_refused(self):
        for key, value in (("BUTLER_MVP01_ISOLATED_ENV_FILE", str(self.env_file)),
                           ("BUTLER_MVP01_ISOLATED_PROJECT", PROJECT), ("BUTLER_MVP01_ISOLATED_PROJECT", "")):
            self.assert_refused_without_docker(self.run_script("start", extra={key: value}))

    def test_commands_outside_the_interface_are_refused(self):
        for args in (("reset",), ("stop",), ("rebuild",), ("restart",), ("pdf-worker", "stop"), ("outage",)):
            self.assert_refused_without_docker(self.run_isolated(*args))

    def test_unsafe_env_files_and_project_names_are_refused(self):
        for changes in ({"BUTLER_POSTGRES_DB": "butler_test_mvp01_owner"}, {"BUTLER_POSTGRES_DB": "butler"},
                        {"BUTLER_HTTPS_PORT": "18444"}, {"COMPOSE_FILE": "x"},
                        {"extra_line": "BUTLER_POSTGRES_DB=butler\n"}):
            self.write_env(**changes)
            self.assert_refused_without_docker(self.run_isolated("start"))
        self.write_env()
        self.assert_refused_without_docker(self.run_isolated("start", BUTLER_MVP01_ISOLATED_PROJECT=OWNER))
        self.assert_refused_without_docker(
            self.run_isolated("start", BUTLER_MVP01_ISOLATED_ENV_FILE=".local/iso-run/iso.env"))

    def test_status_requires_a_start_by_this_tool(self):
        self.assert_refused_without_docker(self.run_isolated("status"))

    def test_existing_candidate_objects_stop_the_start(self):
        self.require_free_candidate_ports()
        result = self.run_isolated("start", FAKE_VOLUMES=json.dumps({"Name": f"{PROJECT}_postgres_data", "Labels": ""}))
        self.assertIn("already exists", result.stdout, result.stderr)
        self.assertFalse(any(" up " in f" {c} " for c in self.calls()))
        self.assertFalse((self.run_dir / "isolated-binding").exists())

    def test_fresh_start_uses_the_overlay_last_and_status_names_the_expected_database(self):
        self.require_free_candidate_ports()
        result = self.run_isolated("start", BUTLER_POSTGRES_DB="butler")
        up = [c for c in self.calls() if " up -d --build" in c]
        self.assertEqual(len(up), 1, result.stdout + result.stderr)
        self.assertIn(f"-p {PROJECT} ", up[0])
        self.assertIn("pdf-ingestion.override.yml -f infra/core/mvp01-isolated.override.yml up", up[0])
        self.assertEqual(list(self.run_dir.glob("preflight.*")), [])
        self.assert_nothing_removed()
        self.log.write_text("")
        status = self.run_isolated("status", FAKE_RUNNING="caddy")
        self.assertEqual(status.returncode, 0, status.stderr)
        runs = [c for c in self.calls() if " run --rm " in c]
        self.assertTrue(runs)
        for call in runs:
            self.assertIn("-e BUTLER_MVP01_FIXTURE_MODE=isolated -e BUTLER_MVP01_EXPECTED_DATABASE=butler_test_mvp01_iso ", call)

    AMBIENT = {"BUTLER_ENV": "production", "BUTLER_POSTGRES_DB": "butler", "BUTLER_HTTPS_PORT": "18444",
               "BUTLER_MVP01_FIXTURE_MODE": "owner", "BUTLER_MVP01_EXPECTED_DATABASE": "butler",
               "BUTLER_MVP01_PEER_PASSWORD": "ambient-peer", "COMPOSE_FILE": "ambient.yml",
               "COMPOSE_PROJECT_NAME": OWNER}

    def seeded_environments(self, runner, run_output):
        curl = self.tmp / "bin" / "curl"
        curl.write_text("#!/bin/sh\nexit 0\n")
        curl.chmod(0o700)
        log = self.tmp / "env.log"
        result = runner("start", **self.AMBIENT, BUTLER_MVP01_OWNER_PASSWORD="synthetic-owner-password",
                        FAKE_ENV_LOG=str(log), FAKE_UP_FAILS="0", FAKE_RUN_OUT=run_output)
        self.assertTrue(log.exists(), result.stderr)
        return [json.loads(line) for line in log.read_text().splitlines()]

    def test_isolated_cleanup_is_confined_to_compose_and_isolated_configuration_wins(self):
        self.require_free_candidate_ports()
        seen = self.seeded_environments(self.run_isolated, "owner=missing")
        compose = [item for item in seen if item["args"][0] == "compose"]
        for item in compose:
            forwarded = {name for flag, name in zip(item["args"], item["args"][1:]) if flag == "-e" and "=" not in name}
            self.assertEqual(set(item["env"]), forwarded, item["args"])
        self.assertTrue(any("up" in item["args"] for item in compose))
        provision = [item for item in compose if "provision" in item["args"]]
        self.assertEqual(len(provision), 1)
        self.assertEqual(provision[0]["env"]["BUTLER_MVP01_OWNER_PASSWORD"], "synthetic-owner-password")
        self.assertNotEqual(provision[0]["env"]["BUTLER_MVP01_PEER_PASSWORD"], "ambient-peer")
        self.assertIn("BUTLER_MVP01_FIXTURE_MODE=isolated", provision[0]["args"])
        self.assertIn("BUTLER_MVP01_EXPECTED_DATABASE=butler_test_mvp01_iso", provision[0]["args"])
        # The wrapper's own environment is untouched: its non-Compose Docker calls still inherit it.
        outer = [item for item in seen if item["args"][:2] == ["network", "ls"]]
        self.assertTrue(outer)
        for key, value in self.AMBIENT.items():
            self.assertEqual(outer[0]["env"].get(key), value)

    def test_owner_path_does_not_scrub_and_passes_owner_mode_explicitly(self):
        # 'status' probes no port, so this runs even while a real owner rehearsal is up. Docker is the fake one.
        self.base.config(self)
        log = self.tmp / "env.log"
        result = self.run_script("status", extra={**self.AMBIENT, "FAKE_ENV_LOG": str(log), "FAKE_RUNNING": "caddy"})
        self.assertEqual(result.returncode, 0, result.stderr)
        seen = [json.loads(line) for line in log.read_text().splitlines()]
        compose = [item for item in seen if item["args"][0] == "compose"]
        self.assertTrue(compose)
        for item in compose:
            for key, value in self.AMBIENT.items():
                self.assertEqual(item["env"].get(key), value, item["args"])
        runs = [item["args"] for item in compose if "run" in item["args"]]
        self.assertTrue(runs)
        for args in runs:
            self.assertIn("BUTLER_MVP01_FIXTURE_MODE=owner", args)
            self.assertIn("BUTLER_MVP01_EXPECTED_DATABASE=butler_test_mvp01_owner", args)


class FixtureGuardTests(unittest.TestCase):
    OWNER_DB = "butler_test_mvp01_owner"
    ISO_DB = "butler_test_mvp01_iso"

    def guard(self, mode, expected, configured, actual=None, env="test", relation_owner=True):
        db = mock.MagicMock()
        db.scalar.side_effect = [relation_owner, actual or configured, None, None]
        names = ("sqlalchemy", "app", "app.config", "app.db", "app.manage", "app.models")
        modules = {name: mock.MagicMock() for name in names}
        modules["app.config"].settings = mock.Mock(env=env, postgres_db=configured)
        modules["app.db"].SessionLocal.begin.return_value.__enter__.return_value = db
        modules["app.db"].SessionLocal.begin.return_value.__exit__.return_value = False
        with mock.patch.dict(sys.modules, modules), mock.patch.dict(os.environ), \
                mock.patch.object(sys, "argv", ["-", "check"]), contextlib.redirect_stdout(io.StringIO()):
            for key, value in (("BUTLER_MVP01_FIXTURE_MODE", mode), ("BUTLER_MVP01_EXPECTED_DATABASE", expected)):
                os.environ.pop(key, None)
                if value is not None:
                    os.environ[key] = value
            runpy.run_path(str(REPO / "scripts" / "mvp01-owner-fixtures.py"))

    def refused(self, *args, **kwargs):
        with self.assertRaises(RuntimeError, msg=(args, kwargs)):
            self.guard(*args, **kwargs)

    def test_default_accepts_only_the_owner_database(self):
        self.guard(None, None, self.OWNER_DB)
        self.refused(None, None, self.ISO_DB)

    def test_a_leaked_expectation_authorizes_nothing(self):
        self.refused(None, self.ISO_DB, self.ISO_DB)
        self.guard(None, self.ISO_DB, self.OWNER_DB)

    def test_explicit_valid_pairs(self):
        self.guard("owner", self.OWNER_DB, self.OWNER_DB)
        self.guard("isolated", self.ISO_DB, self.ISO_DB)

    def test_mismatched_incomplete_or_owner_like_pairs_are_refused(self):
        for mode, name in (("owner", self.ISO_DB), ("isolated", self.OWNER_DB), ("isolated", self.OWNER_DB + "_x"),
                           ("isolated", "butler"), ("isolated", ""), ("isolated", None), ("owner", None),
                           ("", self.OWNER_DB), ("ISOLATED", self.ISO_DB)):
            self.refused(mode, name, name or self.OWNER_DB)
        self.refused("isolated", self.ISO_DB, "butler_test_other")
        self.refused("isolated", self.ISO_DB, self.OWNER_DB)

    def test_environment_live_database_and_relation_owner_are_still_checked(self):
        for case in ({"actual": "butler_test_other"}, {"env": "production"}, {"relation_owner": False}):
            self.refused("isolated", self.ISO_DB, self.ISO_DB, **case)
            self.refused(None, None, self.OWNER_DB, **case)


check_spec = importlib.util.spec_from_file_location("owner_check", REPO / "scripts" / "mvp01-owner-check.py")
owner_check = importlib.util.module_from_spec(check_spec)
check_spec.loader.exec_module(owner_check)


class ReminderPreferenceTests(unittest.TestCase):
    NIGHT = {"enabled": True, "revision": 3, "quiet_start": 1320, "quiet_end": 420}
    ISOLATED = "https://localhost:28444"

    def saves(self, flag, origin, prefs):
        session = mock.Mock()
        session.call.side_effect = [(200, prefs), (200, {})]
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(io.StringIO()):
            os.environ.pop("BUTLER_MVP01_ISOLATED_CHECK", None)
            if flag is not None:
                os.environ["BUTLER_MVP01_ISOLATED_CHECK"] = flag
            owner_check.ensure_reminders(session, origin)
        return [call.args[1] for call in session.call.call_args_list if call.args[0].endswith("/save")]

    def test_owner_mode_keeps_existing_quiet_hours(self):
        for flag, origin in ((None, "https://localhost:18444"), (None, self.ISOLATED), ("0", self.ISOLATED),
                             ("true", self.ISOLATED), ("1 ", self.ISOLATED), ("1", "https://localhost:18444"),
                             ("1", "http://localhost:28444"), ("1", "https://example.invalid:28444"),
                             ("1", "https://localhost:28444.example.invalid"), ("1", "https://localhost:443")):
            self.assertEqual(self.saves(flag, origin, self.NIGHT), [], (flag, origin))

    def test_owner_mode_still_enables_disabled_reminders(self):
        self.assertEqual(len(self.saves(None, "https://localhost:18444", {"enabled": False})), 1)

    def test_isolated_mode_removes_quiet_hours_only_when_needed(self):
        saved = self.saves("1", self.ISOLATED, self.NIGHT)
        self.assertEqual([(s["quiet_start"], s["quiet_end"], s["expected_revision"]) for s in saved], [(0, 0, 3)])
        self.assertEqual(self.saves("1", self.ISOLATED, {**self.NIGHT, "quiet_start": 0, "quiet_end": 0}), [])


if __name__ == "__main__":
    unittest.main()
