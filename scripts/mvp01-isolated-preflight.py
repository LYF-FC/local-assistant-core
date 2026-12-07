#!/usr/bin/env python3
"""Fail-closed preflight for an isolated synthetic Compose project beside the installed MVP-01 owner stack.

Standard library only. It runs no Docker command and writes nothing: it judges captured files
(`compose config --format json`, `network inspect`, `ps -a` and `volume ls` with `--format json`) and probes
the two candidate loopback ports. `mvp01-owner.sh` isolated mode makes those captures; `--check-env <iso.env>`
only checks the env file. Environment values are never printed.
A pass describes those captures only; it is not a launch, a test of the stack or acceptance.

Exit status: 0 no finding, 1 refused (findings listed), 2 an input is missing or unreadable.
"""

import argparse
import ipaddress
import json
import re
import socket
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"local-assistant-core-mvp01-iso-[a-z0-9][a-z0-9-]{0,19}")
OWNER_DATABASE = "butler_test_mvp01_owner"
OWNER_SUBNET = ipaddress.ip_network("172.29.243.0/28")
RESERVED_PORTS = {8080, 8443, 18081, 18444, 11434}
PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
SERVICES = {"postgres", "migrate", "role_setup", "api", "web", "caddy", "reminder_worker", "filing_worker",
            "synthetic_ledger_init", "synthetic_answer_model", "pdf_worker"}
BINDS = (("caddy", "infra/core/Caddyfile", "/etc/caddy/Caddyfile"),
         ("synthetic_answer_model", "scripts/synthetic-answer-model.py", "/opt/synthetic-answer-model.py"))
FORBIDDEN = ("container_name", "privileged", "cap_add", "devices", "pid", "ipc", "volumes_from", "env_file",
             "secrets", "configs", "external_links")
LABEL = "com.docker.compose.project"


ENV_KEYS = {"BUTLER_ENV", "BUTLER_POSTGRES_DB", "BUTLER_POSTGRES_USER", "BUTLER_POSTGRES_PASSWORD",
            "BUTLER_RUNTIME_PASSWORD", "BUTLER_HTTP_PORT", "BUTLER_HTTPS_PORT", "BUTLER_AUTH_ORIGIN",
            "BUTLER_SPEECH_ENABLED", "BUTLER_MVP01_MARKER", "BUTLER_ISOLATED_SUBNET", "BUTLER_ISOLATED_IP_RANGE",
            "BUTLER_ISOLATED_PROXY_IP"}


def check_env_file(path, root=ROOT):
    """The resolved state directory of an acceptable isolated env file; messages never carry a file value."""
    if not path.is_absolute():
        raise ValueError("path must be absolute")
    if path.name != "iso.env" or path.is_symlink() or not path.is_file():
        raise ValueError("must be an existing regular file named iso.env")
    state, root = path.parent.resolve(), Path(root).resolve()
    if state.name == "mvp01-owner" or (state / "mvp01-owner.env").exists():
        raise ValueError("must not live in owner rehearsal state")
    if root in (state, *state.parents) and root / ".local" not in state.parents:
        raise ValueError("inside the checkout must be under .local/")
    if any(stat.S_IMODE(item.stat().st_mode) & 0o077 for item in (path, state)):
        raise ValueError("and its directory must be private (0600 and 0700)")
    values = {}
    for line in path.read_text().splitlines():
        if not line:
            continue
        match = re.fullmatch(r"([A-Z0-9_]+)=([A-Za-z0-9_.:/-]+)", line)
        if not match or match[1] in values:
            raise ValueError("has a duplicate key or a line that is not plain KEY=value")
        values[match[1]] = match[2]
    if set(values) != ENV_KEYS:
        raise ValueError(f"keys differ from the required set: {sorted(set(values) ^ ENV_KEYS)}")
    database = values["BUTLER_POSTGRES_DB"]
    if not re.fullmatch(r"butler_test_[a-z0-9_]{1,51}", database) or database.startswith(OWNER_DATABASE):
        raise ValueError("database must be a distinct disposable butler_test_ name")
    ports = [values["BUTLER_HTTP_PORT"], values["BUTLER_HTTPS_PORT"]]
    if ports[0] == ports[1] or any(not re.fullmatch(r"[1-9][0-9]{3,4}", p) or not 1024 <= int(p) <= 65535
                                   or int(p) in RESERVED_PORTS for p in ports):
        raise ValueError("ports must be two different unreserved unprivileged ports")
    if values["BUTLER_AUTH_ORIGIN"] != f"https://localhost:{ports[1]}":
        raise ValueError("origin must be https://localhost:<HTTPS port>")
    if values["BUTLER_SPEECH_ENABLED"] != "false":
        raise ValueError("speech must be disabled")
    return state


def check_config(config, project, http_port, https_port, root=ROOT, database=None):
    """Findings for the rendered candidate configuration, and its app subnet if one could be read."""
    found = []

    def need(condition, message):
        if not condition:
            found.append(message)

    need(config.get("name") == project, "rendered project name differs from the candidate")
    services = config.get("services") or {}
    need(set(services) == SERVICES, f"service set differs: {sorted(set(services) ^ SERVICES)}")
    networks, volumes = config.get("networks") or {}, config.get("volumes") or {}
    for kind, objects in (("network", networks), ("volume", volumes)):
        for key, value in objects.items():
            value = value or {}
            need(value.get("name") == f"{project}_{key}", f"{kind} {key} is not named inside the candidate project")
            need(not value.get("external"), f"{kind} {key} is external")
            need(not value.get("driver_opts") and value.get("driver") in (None, "local", "bridge"),
                 f"{kind} {key} has a custom driver or driver options")
    for key in ("app", "data", "edge"):
        need((networks.get(key) or {}).get("internal") is True, f"network {key} is not internal")

    allowed = {(service, str(Path(root) / source), target) for service, source, target in BINDS}
    published = {}
    for name, service in services.items():
        for key in FORBIDDEN:
            need(not service.get(key), f"service {name} sets {key}")
        need(not (service.get("build") is not None and service.get("image")),
             f"service {name} tags a built image another project could share")
        mode = service.get("network_mode")
        need(mode in (None, "none", "service:api"), f"service {name} uses network_mode {mode}")
        for network in service.get("networks") or {}:
            need(network in networks, f"service {name} joins an undeclared network")
            need(name == "caddy" or (networks.get(network) or {}).get("internal") is True,
                 f"service {name} joins a network that is not internal")
        for mount in service.get("volumes") or []:
            if mount.get("type") == "volume":
                need(mount.get("source") in volumes, f"service {name} mounts an undeclared volume")
            elif mount.get("type") == "bind":
                need((name, mount.get("source"), mount.get("target")) in allowed and mount.get("read_only") is True,
                     f"service {name} has a bind mount outside the read-only allowlist: {mount.get('target')}")
            else:
                need(mount.get("type") == "tmpfs", f"service {name} has an unsupported mount type")
        if service.get("ports"):
            published[name] = service["ports"]
        env = service.get("environment") or {}
        if "BUTLER_ENV" in env:
            need(env["BUTLER_ENV"] == "test", f"service {name}: BUTLER_ENV is not test")
        for key in ("BUTLER_POSTGRES_DB", "POSTGRES_DB"):
            if key in env:
                need(str(env[key]).startswith("butler_test_") and env[key] != OWNER_DATABASE,
                     f"service {name}: database is not a separate butler_test_ database")
                need(database is None or env[key] == database, f"service {name}: database differs from the expected one")
        if "BUTLER_AUTH_ORIGIN" in env:
            need(env["BUTLER_AUTH_ORIGIN"] == f"https://localhost:{https_port}",
                 f"service {name}: origin differs from the candidate HTTPS port")
        need(str(env.get("BUTLER_SPEECH_ENABLED", "false")).lower() == "false", f"service {name}: speech is enabled")

    api = services.get("api") or {}
    api_env = api.get("environment") or {}
    need(api_env.get("BUTLER_ENV") == "test", "api: BUTLER_ENV is missing or not test")
    need(api_env.get("BUTLER_OLLAMA_URL") == "http://127.0.0.1:11435", "api does not use the simulated answer model")
    need(set(published) == {"caddy"}, "only caddy may publish ports, and it must")
    ports = sorted((str(p.get("host_ip")), str(p.get("published")), str(p.get("target"))) for p in published.get("caddy", []))
    need(ports == sorted([("127.0.0.1", str(http_port), "8080"), ("127.0.0.1", str(https_port), "8443")]),
         "caddy ports are not exactly the two candidate ports on 127.0.0.1")

    subnet = None
    try:
        entries = networks["app"]["ipam"]["config"]
        if len(entries) != 1:
            raise ValueError("more than one subnet")
        subnet = ipaddress.ip_network(entries[0]["subnet"])
        pool = ipaddress.ip_network(entries[0]["ip_range"])
        proxy = ipaddress.ip_address(services["caddy"]["networks"]["app"]["ipv4_address"])
        command = api["command"]
        trusted = [command[i + 1] for i, part in enumerate(command) if part == "--forwarded-allow-ips"]
        need(subnet.version == 4 and subnet.prefixlen == 28 and any(subnet.subnet_of(n) for n in PRIVATE),
             "app subnet is not a private IPv4 /28")
        need(not subnet.overlaps(OWNER_SUBNET), "app subnet overlaps the owner stack subnet")
        need(pool.subnet_of(subnet), "ip_range is outside the app subnet")
        need(proxy in subnet and proxy not in pool and proxy not in (subnet[0], subnet[1], subnet[-1]),
             "proxy address is not a safe static address")
        need(trusted == [str(proxy)], "api must trust exactly the caddy address")
    except (KeyError, TypeError, ValueError, IndexError):
        found.append("app subnet, proxy address or trusted-proxy setting is missing or malformed")
    return found, subnet


def labels_of(item):
    labels = item.get("Labels") or {}
    if isinstance(labels, str):
        labels = dict(part.split("=", 1) for part in labels.split(",") if "=" in part)
    return labels


def check_inventory(project, subnet, networks, containers, volumes):
    """Findings against what already exists. The candidate must be completely new."""
    found = []
    for kind, items, key in (("network", networks, "Name"), ("container", containers, "Names"), ("volume", volumes, "Name")):
        for item in items:
            name = item[key]
            if labels_of(item).get(LABEL) == project or name.startswith((project + "_", project + "-")):
                found.append(f"candidate {kind} already exists: {name}")
    for network in networks:
        for config in (network.get("IPAM") or {}).get("Config") or []:
            other = ipaddress.ip_network(config["Subnet"])
            if subnet is not None and other.version == subnet.version and other.overlaps(subnet):
                found.append(f"app subnet overlaps existing network {network['Name']}")
    return found


def port_busy(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def preflight(project, http_port, https_port, config, networks, containers, volumes, busy=port_busy, root=ROOT, database=None):
    found = []
    if not NAME.fullmatch(project):
        found.append("project name must be local-assistant-core-mvp01-iso-<suffix>")
    if http_port == https_port or any(p in RESERVED_PORTS or not 1024 <= p <= 65535 for p in (http_port, https_port)):
        found.append("ports must be two different unprivileged ports not reserved by the owner or default stacks")
    else:
        found += [f"loopback port {p} is in use" for p in (http_port, https_port) if busy(p)]
    # Docker always lists its built-in networks, so an empty list means the capture failed.
    if not networks:
        found.append("network capture is empty")
    config_found, subnet = check_config(config, project, http_port, https_port, root, database)
    return found + config_found + check_inventory(project, subnet, networks, containers, volumes)


def json_lines(text):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) == 2 and argv[0] == "--check-env":
        try:
            print(check_env_file(Path(argv[1])))
        except (OSError, ValueError) as error:
            print(f"REFUSE isolated env file {error if type(error) is ValueError else 'is unreadable'}", file=sys.stderr)
            return 1
        return 0
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True)
    parser.add_argument("--database", help="expected database name in the rendered configuration")
    parser.add_argument("--http-port", type=int, required=True)
    parser.add_argument("--https-port", type=int, required=True)
    for name in ("config", "networks", "containers", "volumes"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        found = preflight(args.project, args.http_port, args.https_port,
                          json.loads(args.config.read_text()), json.loads(args.networks.read_text()),
                          json_lines(args.containers.read_text()), json_lines(args.volumes.read_text()),
                          database=args.database)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"UNREADABLE INPUT ({type(error).__name__}); nothing was judged", file=sys.stderr)
        return 2
    for item in found:
        print("REFUSE " + item)
    print(f"{len(found)} finding(s)" if found else "PASS: captures show a separate synthetic project; nothing was started")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
