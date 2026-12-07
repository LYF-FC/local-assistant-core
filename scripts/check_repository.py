"""Offline repository invariants. Not a substitute for a full secret scanner."""
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


MASTER = "PROJECT_MASTER.md"
LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")


class ComposeLoader(yaml.SafeLoader):
    """SafeLoader that also reads Compose's ``!override`` and ``!reset``. Other tags still raise."""


def _override(loader, node):
    # The value replaces the base one: read it with its normal YAML type, so the rules still see it.
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    plain = (node.style is None, node.style is not None)
    tag = loader.resolve(yaml.ScalarNode, node.value, plain)
    return loader.construct_object(yaml.ScalarNode(tag, node.value, style=node.style))


# Compose removes a reset value whatever is written after the tag, so it must not satisfy a rule.
ComposeLoader.add_constructor("!override", _override)
ComposeLoader.add_constructor("!reset", lambda loader, node: None)


def load_compose(text):
    return yaml.load(text, Loader=ComposeLoader)


def drafting_errors(drafting):
    errors = []
    networks, services = drafting["networks"], drafting["services"]
    relay = services.get("invoice_model_relay", {})
    if services["api"].get("networks") != ["invoice_model"] or networks.get("invoice_model") != {"internal": True}:
        errors.append("invoice drafting may add only its internal network to the API")
    if any((config or {}).get("ports") or (config or {}).get("network_mode") for config in services.values()):
        errors.append("invoice drafting must publish no port and share no network namespace")
    if relay.get("profiles") != ["invoice-drafts"] or set(relay.get("networks") or {}) != {"invoice_model", "invoice_model_host"}:
        errors.append("invoice model relay must stay opt-in on its two dedicated networks")
    if relay.get("read_only") is not True or relay.get("cap_drop") != ["ALL"] or "volumes" in relay:
        errors.append("invoice model relay: read-only root, dropped capabilities and no volumes required")
    return errors


def check_master(root: Path) -> list[str]:
    """High-value, reliable checks of the authoritative master against its inputs."""
    from build_feature_overview import ID

    errors = []
    master = root / MASTER
    if not master.is_file():
        return [f"{MASTER}: authoritative project master is missing"]
    text = master.read_text()
    found = re.search(r"revision `([a-f0-9]{40})`", text)
    snapshot = json.loads((root / "docs/FEATURE_PROGRESS.json").read_text())["snapshot"]["main_sha"]
    if not found or found.group(1) != snapshot:
        errors.append(f"{MASTER}: snapshot revision must equal docs/FEATURE_PROGRESS.json snapshot main_sha")
    register = (root / "docs/FEATURE_REGISTER.md").read_text()
    known = set(re.findall(rf"^\| ({ID}) \|", register, re.M))
    cited = set(re.findall(rf"\b{ID}\b", text))
    for identifier in sorted(cited - known):
        errors.append(f"{MASTER}: {identifier} is not a register identifier")
    for identifier in (f"MVP-0{n}" for n in range(1, 6)):
        if identifier not in cited:
            errors.append(f"{MASTER}: acceptance gate {identifier} is not mapped")
    for name in (MASTER, "ROADMAP.md"):
        for target in LINK.findall((root / name).read_text()):
            if not target.startswith(("http://", "https://", "mailto:")) and not (root / name).parent.joinpath(target).exists():
                errors.append(f"{name}: broken relative link {target}")
    return errors


def check(root: Path = ROOT) -> list[str]:
    errors = []
    for path in (root / ".github/workflows").glob("*.yml"):
        text = path.read_text()
        if "pull_request_target" in text or "self-hosted" in text:
            errors.append(f"{path.name}: unsafe workflow trust boundary")
        for action in re.findall(r"uses:\s*(\S+)", text):
            if not re.fullmatch(r"[\w./-]+@[a-f0-9]{40}", action):
                errors.append(f"{path.name}: action must use a full SHA: {action}")
        document = yaml.safe_load(text)
        if document.get("permissions") != {"contents": "read"}:
            errors.append(f"{path.name}: default token must be read-only")
    compose = load_compose((root / "infra/core/compose.yml").read_text())
    if "ports" in compose["services"]["postgres"]:
        errors.append("database must not publish a host port")
    for port in compose["services"]["caddy"]["ports"]:
        if not port.startswith("127.0.0.1:"):
            errors.append("foundation entry must bind loopback")
    for service in ("api", "web", "migrate", "role_setup"):
        config = compose["services"][service]
        if not config.get("read_only") or "ALL" not in config.get("cap_drop", []):
            errors.append(f"{service}: read-only root and dropped capabilities required")
    for name, config in compose["services"].items():
        if name != "caddy" and "ingress" in config.get("networks", []):
            errors.append(f"{name}: only Caddy may use ingress")
    api_env = compose["services"]["api"]["environment"]
    if api_env.get("BUTLER_POSTGRES_USER") != "butler_runtime" or "BUTLER_RUNTIME_PASSWORD" not in api_env.get("BUTLER_POSTGRES_PASSWORD", ""):
        errors.append("API must use separate restricted runtime credentials")
    if compose["services"]["api"]["depends_on"].get("role_setup", {}).get("condition") != "service_completed_successfully":
        errors.append("API must wait for restricted-role setup")
    command = compose["services"]["api"].get("command", [])
    if "--forwarded-allow-ips" not in command or command[command.index("--forwarded-allow-ips") + 1] != "172.29.243.2":
        errors.append("API must trust only the fixed Caddy proxy address")
    proxy_networks = compose["services"]["caddy"]["networks"]
    if not isinstance(proxy_networks, dict) or proxy_networks.get("app", {}).get("ipv4_address") != "172.29.243.2":
        errors.append("Caddy must use the fixed trusted app-network address")
    if compose["networks"]["app"].get("ipam", {}).get("config") != [{"subnet": "172.29.243.0/28", "ip_range": "172.29.243.8/29"}]:
        errors.append("Proxy app network must use the isolated reviewed subnet")
    drafting = load_compose((root / "infra/core/invoice-drafts.override.yml").read_text())
    errors.extend(drafting_errors(drafting))
    for name, path in ((n, p) for p in (root / "infra/core").glob("*.yml") for n, c in (load_compose(p.read_text()).get("services") or {}).items() if n != "invoice_model_relay" and "invoice_model_host" in ((c or {}).get("networks") or [])):
        errors.append(f"{path.name}: {name} must not join the invoice model host network")
    # Scan only source-controlled candidates; runtime environments are intentionally excluded.
    import subprocess
    paths = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=root, text=True).splitlines()
    secret_patterns = [r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", r"(?:sk-proj-|github_pat_)[A-Za-z0-9_-]{24,}"]
    for name in paths:
        path = root / name
        if not path.is_file():
            continue
        if name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
            errors.append(f"{name}: real environment file in source")
        text = path.read_text(errors="replace")
        if any(re.search(pattern, text) for pattern in secret_patterns):
            errors.append(f"{name}: possible private credential")
    # A known static dashboard is documentation only while its output is exactly
    # reproducible from reviewed data and the trusted generator/template.
    from build_feature_overview import compare_outputs, expected_outputs
    try:
        _, outputs = expected_outputs(root)
        errors.extend(compare_outputs(root, outputs))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        errors.append(f"Feature overview: {exc}")
    errors.extend(check_master(root))
    return errors


if __name__ == "__main__":
    failures = check()
    for failure in failures:
        print(failure)
    if failures:
        raise SystemExit(1)
    print("Repository policy checks passed")
