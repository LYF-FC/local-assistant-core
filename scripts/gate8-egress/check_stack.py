"""Preflight judgements for the Gate 8 G8-A harness. Standard library only; runs no Docker command itself.

    check_stack.py inventory <project> <http-port> <https-port> <external-network> <networks.json> <containers.json> <volumes.json>
    docker compose ... --profile '*' config --format json | check_stack.py config <http-port> <https-port>

`inventory` refuses when a pinned subnet, a loopback port, the project name or the extra network name is already in use.
`config` judges the RENDERED Compose file before anything starts. Findings only, never a value of an environment
variable (the rendered file holds throwaway passwords). Exit 0: no finding. Exit 1: refused.
"""

import ipaddress
import json
import socket
import sys

PINNED = {"app": "172.29.250.0/28", "edge": "172.29.250.16/28", "data": "172.29.250.32/28", "ingress": "172.29.250.48/28"}
EXTERNAL_SUBNET = "172.29.250.64/28"


def inventory(project, http, https, external, networks_file, containers_file, volumes_file):
    bad = []
    pinned = [ipaddress.ip_network(n) for n in (*PINNED.values(), EXTERNAL_SUBNET)]
    for net in json.load(open(networks_file)):
        for entry in (net.get("IPAM") or {}).get("Config") or []:
            subnet = entry.get("Subnet")
            if subnet and any(ipaddress.ip_network(subnet, strict=False).overlaps(p) for p in pinned):
                bad.append(f"Docker network {net.get('Name')!r} overlaps the pinned subnets ({subnet})")
        if (net.get("Labels") or {}).get("com.docker.compose.project") == project:
            bad.append(f"Docker network {net.get('Name')!r} already belongs to project {project}")
        if net.get("Name") == external:
            bad.append(f"Docker network {external!r} already exists")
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


def config(http, https, rendered):
    services, networks = rendered["services"], rendered["networks"]
    bad = []
    for name, subnet in PINNED.items():
        got = [c.get("subnet") for c in networks.get(name, {}).get("ipam", {}).get("config", [])]
        if got != [subnet]:
            bad.append(f"network {name} subnets {got}, wanted [{subnet}]")
    if networks["app"]["ipam"]["config"][0].get("ip_range") != "172.29.250.8/29":
        bad.append("app ip_range is not pinned to 172.29.250.8/29")
    if services["caddy"]["networks"]["app"].get("ipv4_address") != "172.29.250.2":
        bad.append("caddy is not pinned to 172.29.250.2")
    if "172.29.250.2" not in services["api"]["command"] or "172.29.243.2" in services["api"]["command"]:
        bad.append("api does not trust exactly the pinned proxy address")
    published = sorted((p.get("host_ip"), str(p.get("published"))) for s in services.values() for p in s.get("ports", []))
    if published != sorted([("127.0.0.1", http), ("127.0.0.1", https)]):
        bad.append(f"published ports are {published}")
    for name, net in networks.items():
        if net.get("external"):
            bad.append(f"network {name} is external: the stack must only use networks it creates")
    for name, service in services.items():
        if service.get("network_mode"):
            bad.append(f"{name} uses network_mode {service['network_mode']!r}: no host or shared networking is allowed")
    # The one service this case cuts is api; the database must not be reachable by anything but the data network.
    if sorted(services["api"].get("networks", {})) != ["app", "data"]:
        bad.append(f"api networks are {sorted(services['api'].get('networks', {}))}, wanted ['app', 'data']")
    if sorted(services["postgres"].get("networks", {})) != ["data"]:
        bad.append("postgres is not on the data network alone")
    if services["api"]["environment"].get("BUTLER_POSTGRES_USER") != "butler_runtime":
        bad.append("api does not run as the restricted runtime role")
    if services["api"]["environment"].get("BUTLER_ENV") != "development":
        bad.append("api is not BUTLER_ENV=development")
    if "host.docker.internal" not in services["api"]["environment"].get("BUTLER_OLLAMA_URL", ""):
        bad.append("api model relay setting was changed")
    return bad


def main(argv):
    if argv[0] == "inventory":
        bad = inventory(*argv[1:8])
    elif argv[0] == "config":
        bad = config(argv[1], argv[2], json.load(sys.stdin))
    else:
        sys.exit(__doc__)
    for problem in bad:
        print(f"REFUSED {problem}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
