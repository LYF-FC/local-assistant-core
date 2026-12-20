"""Preflight judgements for the Spec 117 browser harness. Standard library only; runs no Docker command itself.

    check_stack.py inventory <project> <http-port> <https-port> <networks.json> <containers.json> <volumes.json>
    docker compose ... --profile '*' config --format json | check_stack.py config <destination> <http-port> <https-port>

`inventory` refuses when a pinned network, a loopback port or the project name is already in use. `config` judges the
RENDERED Compose file before anything starts. Findings only, never a value of an environment variable (the rendered file
holds throwaway passwords). Exit 0: no finding. Exit 1: refused.
"""

import ipaddress
import json
import socket
import sys

PINNED = {"app": "172.29.249.0/28", "edge": "172.29.249.16/28", "data": "172.29.249.32/28", "ingress": "172.29.249.48/28"}
BIND_TARGET = "/var/lib/butler-filing-folder"
FAMILY_SERVICES = ("api", "migrate", "role_setup", "filing_folder_init", "filing_folder_authority", "filing_folder_worker")
# Only the services of the override files this harness leaves out. The profile-gated workers of compose.yml (calendar,
# reminder, routine) appear in a `--profile '*'` rendering but are never started and stay closed on family_alpha anyway.
FORBIDDEN_SERVICES = {"filing_worker", "synthetic_ledger_init", "synthetic_answer_model"}


def inventory(project, http, https, networks_file, containers_file, volumes_file):
    bad = []
    pinned = [ipaddress.ip_network(n) for n in PINNED.values()]
    for net in json.load(open(networks_file)):
        for entry in (net.get("IPAM") or {}).get("Config") or []:
            subnet = entry.get("Subnet")
            if subnet and any(ipaddress.ip_network(subnet, strict=False).overlaps(p) for p in pinned):
                bad.append(f"Docker network {net.get('Name')!r} overlaps the pinned subnets ({subnet})")
        if (net.get("Labels") or {}).get("com.docker.compose.project") == project:
            bad.append(f"Docker network {net.get('Name')!r} already belongs to project {project}")
    for label, path in (("container", containers_file), ("volume", volumes_file)):
        for line in open(path).read().splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            labels = item.get("Labels") or ""  # `docker ... --format json` renders labels as one "k=v,k=v" string
            pairs = labels.split(",") if isinstance(labels, str) else [f"{k}={v}" for k, v in labels.items()]
            if f"com.docker.compose.project={project}" in pairs or str(item.get("Names", item.get("Name", ""))).startswith(project):
                bad.append(f"a {label} of project {project} already exists: {item.get('Names', item.get('Name'))}")
    for port in (http, https):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
            if probe.connect_ex(("127.0.0.1", int(port))) == 0:
                bad.append(f"loopback port {port} is already in use")
    return bad


def config(destination, http, https, rendered):
    services, networks = rendered["services"], rendered["networks"]
    bad = []
    for name, subnet in PINNED.items():
        got = [c.get("subnet") for c in networks.get(name, {}).get("ipam", {}).get("config", [])]
        if got != [subnet]:
            bad.append(f"network {name} subnets {got}, wanted [{subnet}]")
    if networks["app"]["ipam"]["config"][0].get("ip_range") != "172.29.249.8/29":
        bad.append("app ip_range is not pinned to 172.29.249.8/29")
    if services["caddy"]["networks"]["app"].get("ipv4_address") != "172.29.249.2":
        bad.append("caddy is not pinned to 172.29.249.2")
    if "172.29.249.2" not in services["api"]["command"] or "172.29.243.2" in services["api"]["command"]:
        bad.append("api does not trust exactly the pinned proxy address")
    published = sorted((p.get("host_ip"), str(p.get("published"))) for s in services.values() for p in s.get("ports", []))
    if published != sorted([("127.0.0.1", http), ("127.0.0.1", https)]):
        bad.append(f"published ports are {published}")
    # The whole stack is the family installation: one closed environment value, no development/test stand-in.
    for name in FAMILY_SERVICES:
        if name not in services:
            bad.append(f"expected service {name} is missing")
            continue
        if services[name]["environment"].get("BUTLER_ENV") != "family_alpha":
            bad.append(f"{name} is not BUTLER_ENV=family_alpha")
    for name in sorted(FORBIDDEN_SERVICES & set(services)):
        bad.append(f"{name} must not be part of the family_alpha stack")
    for name in ("api", "filing_folder_init", "filing_folder_authority", "filing_folder_worker"):
        env = services.get(name, {}).get("environment", {})
        if env.get("BUTLER_FILING_FOLDER_MODE") != "family_alpha":
            bad.append(f"{name} is not in family_alpha mode")
        if env.get("BUTLER_FILING_FOLDER_ALLOWED_SHA256", ""):
            bad.append(f"{name} has a prelisted hash: the case must not list one")
    for name in ("api", "filing_folder_worker"):
        user = services.get(name, {}).get("environment", {}).get("BUTLER_POSTGRES_USER")
        if user != "butler_runtime":
            bad.append(f"{name} does not run as the restricted runtime role")
    if "--destination" not in services.get("filing_folder_worker", {}).get("command", []) or "folder" not in services["filing_folder_worker"]["command"]:
        bad.append("the worker is not the folder-only worker")
    binds = [v for s in services.values() for v in s.get("volumes", []) if v.get("type") == "bind" and v.get("target") == BIND_TARGET]
    if not binds or any(v.get("source") != destination or v.get("bind", {}).get("create_host_path") is not False for v in binds):
        bad.append("the filing folder bind does not name exactly the destination, or may create it")
    if any(v.get("type") == "bind" and v.get("source", "").startswith(destination) and v.get("target") != BIND_TARGET for s in services.values() for v in s.get("volumes", [])):
        bad.append("the destination is mounted somewhere else too")
    if any(v.get("target") == BIND_TARGET for n, s in services.items() for v in s.get("volumes", []) if n in {"api", "web", "caddy", "pdf_worker"}):
        bad.append("the API side mounts the filing folder")
    return bad


def main(argv):
    if argv[0] == "inventory":
        bad = inventory(*argv[1:7])
    elif argv[0] == "config":
        bad = config(argv[1], argv[2], argv[3], json.load(sys.stdin))
    else:
        sys.exit(__doc__)
    for problem in bad:
        print(f"REFUSED {problem}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
