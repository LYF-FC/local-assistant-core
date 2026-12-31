"""Offline repository invariants. Not a substitute for a full secret scanner."""

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


MASTER = "PROJECT_MASTER.md"
LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")


class ComposeLoader(yaml.SafeLoader):
    """SafeLoader plus Compose's ``!override`` on a list. Use through ``load_compose``."""


ComposeLoader.add_constructor("!override", lambda loader, node: loader.construct_sequence(node, deep=True))


def load_compose(text, *, allow_override=True):
    """Read a Compose file, refusing whatever PyYAML and Compose might read differently.

    No merge key anywhere, and no tag except ``!override`` on a list. The files that carry security
    rules allow no tag at all. This is checked on the parser events because the loader itself
    silently ignores a tag on a merged value.
    """
    for event in yaml.parse(text, Loader=yaml.SafeLoader):
        tag = getattr(event, "tag", None)
        allowed = allow_override and tag == "!override" and isinstance(event, yaml.SequenceStartEvent)
        merge = isinstance(event, yaml.ScalarEvent) and event.value == "<<"
        if merge or (tag is not None and not allowed):
            problem = "merge key" if merge else f"tag {tag}"
            raise yaml.MarkedYAMLError(problem=f"{problem} is not allowed here", problem_mark=event.start_mark)
    return yaml.load(text, Loader=ComposeLoader)


def load_rules(text):
    return load_compose(text, allow_override=False)


# The whole drafting profile is pinned, values and types. Changing anything in it, adding a setting
# included, fails until the same change is made and reviewed here.
_DRAFT_PIN = {
    "BUTLER_INVOICE_DRAFTS_ENABLED": "${BUTLER_INVOICE_DRAFTS_ENABLED:-false}",
    "BUTLER_INVOICE_DRAFT_MODEL": "${BUTLER_INVOICE_DRAFT_MODEL:-}",
    "BUTLER_INVOICE_DRAFT_DIGEST": "${BUTLER_INVOICE_DRAFT_DIGEST:-}",
    "BUTLER_INVOICE_DRAFT_THINK": "${BUTLER_INVOICE_DRAFT_THINK:-}",
    "BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS": "${BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS:-}",
    "BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS": "${BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS:-}",
}
DRAFTING_PROFILE = {
    "services": {
        "api": {
            "environment": {**_DRAFT_PIN, "BUTLER_INVOICE_DRAFT_URL": "http://invoice-model-relay:11434"},
            "networks": ["invoice_model"],
        },
        "invoice_model_relay": {
            "profiles": ["invoice-drafts"],
            "build": {"context": "../../backend", "dockerfile": "Dockerfile"},
            "restart": "unless-stopped",
            "command": ["python", "-m", "app.invoice_model_relay"],
            "environment": _DRAFT_PIN,
            "extra_hosts": ["host.docker.internal:host-gateway"],
            "networks": {"invoice_model": {"aliases": ["invoice-model-relay"]}, "invoice_model_host": {}},
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "pids_limit": 32,
            "mem_limit": "128m",
        },
        "web": {
            "build": {
                "args": {
                    "VITE_BUTLER_INVOICE_PROTOTYPE": "${VITE_BUTLER_INVOICE_PROTOTYPE:-}",
                    "VITE_BUTLER_INVOICE_LOCAL_DRAFT": "${VITE_BUTLER_INVOICE_LOCAL_DRAFT:-}",
                    "VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS": "${VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS:-}",
                }
            }
        },
    },
    "networks": {"invoice_model": {"internal": True}, "invoice_model_host": {"internal": False}},
}
# Spec 116: the answers profile is pinned the same way and is a sibling of the drafting one. Each
# profile file may define only its own relay and networks; no other file may touch either.
_ANSWER_PIN = {
    "BUTLER_DOCUMENT_ANSWERS_ENABLED": "${BUTLER_DOCUMENT_ANSWERS_ENABLED:-false}",
    "BUTLER_DOCUMENT_ANSWER_MODEL": "${BUTLER_DOCUMENT_ANSWER_MODEL:-}",
    "BUTLER_DOCUMENT_ANSWER_DIGEST": "${BUTLER_DOCUMENT_ANSWER_DIGEST:-}",
    "BUTLER_DOCUMENT_ANSWER_THINK": "${BUTLER_DOCUMENT_ANSWER_THINK:-}",
    "BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS": "${BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS:-}",
    "BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS": "${BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS:-}",
    "BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS": "${BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS:-}",
}
ANSWERS_PROFILE = {
    "services": {
        "api": {
            "environment": {**_ANSWER_PIN, "BUTLER_DOCUMENT_ANSWER_URL": "http://answer-model-relay:11434"},
            "networks": ["answer_model"],
        },
        "answer_model_relay": {
            "profiles": ["answers-local"],
            "build": {"context": "../../backend", "dockerfile": "Dockerfile"},
            "restart": "unless-stopped",
            "command": ["python", "-m", "app.answer_model_relay"],
            "environment": _ANSWER_PIN,
            "extra_hosts": ["host.docker.internal:host-gateway"],
            "networks": {"answer_model": {"aliases": ["answer-model-relay"]}, "answer_model_host": {}},
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "pids_limit": 32,
            "mem_limit": "128m",
        },
    },
    "networks": {"answer_model": {"internal": True}, "answer_model_host": {"internal": False}},
}
# Spec 143: the childcare profile, pinned the same way. The model is chosen in the settings, so no pin is given here.
_CHILDCARE_SWITCH = {"BUTLER_CHILDCARE_MODEL_ENABLED": "${BUTLER_CHILDCARE_MODEL_ENABLED:-false}"}
CHILDCARE_PROFILE = {
    "services": {
        "api": {"environment": _CHILDCARE_SWITCH, "networks": ["childcare_model"]},
        "childcare_model_relay": {
            "profiles": ["childcare-model"],
            "build": {"context": "../../backend", "dockerfile": "Dockerfile"},
            "restart": "unless-stopped",
            "command": ["python", "-m", "app.care_model_relay"],
            "environment": _CHILDCARE_SWITCH,
            "extra_hosts": ["host.docker.internal:host-gateway"],
            "networks": {"childcare_model": {"aliases": ["childcare-model-relay"]}, "childcare_model_host": {}},
            "volumes": ["childcare_model_choice:/var/lib/butler-model-choice"],
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "pids_limit": 32,
            "mem_limit": "128m",
        },
    },
    "networks": {"childcare_model": {"internal": True}, "childcare_model_host": {"internal": False}},
    "volumes": {"childcare_model_choice": None},
}
PROFILES = {
    "invoice-drafts.override.yml": ("invoice drafting", DRAFTING_PROFILE),
    "answers-local.override.yml": ("local answers", ANSWERS_PROFILE),
    "childcare-model.override.yml": ("childcare model", CHILDCARE_PROFILE),
}
RELAYS = {"invoice_model_relay", "answer_model_relay", "childcare_model_relay"}
MODEL_NETWORKS = {name for _, profile in PROFILES.values() for name in profile["networks"]}


def profile_errors(label, reviewed, profile):
    def canonical(value):  # JSON keeps true, 1 and "true" apart; == does not
        return json.dumps(value, sort_keys=True, default=repr)

    if canonical(profile) == canonical(reviewed):
        return []
    services = profile.get("services") or {}
    differs = sorted(
        str(name)
        for name in set(services) | set(reviewed["services"])
        if canonical(services.get(name)) != canonical(reviewed["services"].get(name))
    )
    return [f"{label} profile differs from the reviewed one (services: {differs or 'none; other sections'})"]


def drafting_errors(drafting):
    return profile_errors("invoice drafting", DRAFTING_PROFILE, drafting)


def answers_errors(answers):
    return profile_errors("local answers", ANSWERS_PROFILE, answers)


# Spec 127: one file may open one port beyond loopback, on a named address, and one relay may reach the provider.
EXTERNAL_FILE = "external-access.override.yml"
EXTERNAL_PORT = "${BUTLER_LAN_ADDRESS:?the address of this computer on the home network}:${BUTLER_LAN_PORT:-9443}:9443"
PROVIDER_NETWORKS = {"provider_link", "provider_host"}


def external_errors(name, document):
    errors = []
    services = document.get("services") or {}
    for service, config in services.items():
        for port in (config or {}).get("ports") or []:
            reviewed = name == EXTERNAL_FILE and service == "caddy" and port == EXTERNAL_PORT
            if not reviewed and not str(port).startswith("127.0.0.1:"):
                errors.append(f"{name}: {service} publishes a port beyond loopback")
        joined = PROVIDER_NETWORKS & set((config or {}).get("networks") or [])
        if joined and name not in (EXTERNAL_FILE, "external-access-synthetic.override.yml"):
            errors.append(f"{name}: {service} must not join a provider network")
        if "provider_host" in joined and service not in ("provider_relay", "fake_idp"):
            errors.append(f"{name}: only the provider relay may join provider_host")
    if name == EXTERNAL_FILE:
        relay = services.get("provider_relay") or {}
        if not relay.get("read_only") or relay.get("cap_drop") != ["ALL"] or "ports" in relay:
            errors.append(f"{name}: the provider relay must stay confined and publish nothing")
        if (document.get("networks") or {}).get("provider_link") != {"internal": True}:
            errors.append(f"{name}: provider_link must be internal")
    return errors


def scan_errors(name, document):
    """Rules for every Compose file: only a reviewed profile file may touch its relay or model networks."""
    errors = []
    if "include" in document:
        errors.append(f"{name}: include is not allowed")
    profile = name in PROFILES
    if not profile and MODEL_NETWORKS & set(document.get("networks") or {}):
        errors.append(f"{name}: only a reviewed model profile may declare the model networks")
    for service, config in (document.get("services") or {}).items():
        config = config or {}
        if "extends" in config:
            errors.append(f"{name}: {service} must not use extends")
        if profile:
            continue
        if service in RELAYS:
            errors.append(f"{name}: only a reviewed model profile may define a relay")
        if MODEL_NETWORKS & set(config.get("networks") or []):
            errors.append(f"{name}: {service} must not join a model network")
        if config.get("network_mode") not in (None, "none", "service:api"):
            errors.append(f"{name}: {service} has a network_mode other than none or service:api")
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


def node_toolchain_errors(root: Path) -> list[str]:
    """The Node major must be the same everywhere it is stated, so CI tests what the image ships.

    Sources: .nvmrc, frontend/package.json (engines.node and the @types/node major), frontend/Dockerfile, the setup-node
    steps of every workflow and the readiness pin. A Node upgrade changes all of them in one change.
    """
    found: dict[str, set[str]] = {}

    def note(source: str, major: str | None) -> None:
        if major is not None:
            found.setdefault(source, set()).add(major)

    problems: list[str] = []

    def read(relative: str, required: bool = True) -> str | None:
        path = root / relative
        if path.is_file():
            return path.read_text()
        if required:
            problems.append(f"{relative} is missing, so the Node major cannot be checked")
        return None

    if (text := read(".nvmrc")) is not None:
        match = re.match(r"v?(\d+)", text.strip())
        note(".nvmrc", match[1] if match else "?")
    if (text := read("frontend/package.json")) is not None:
        package = json.loads(text)
        engines = (package.get("engines") or {}).get("node")
        if engines:
            match = re.search(r"(\d+)", engines)
            note("frontend/package.json engines.node", match[1] if match else "?")
        for section in ("dependencies", "devDependencies"):
            types = (package.get(section) or {}).get("@types/node")
            if types:
                match = re.search(r"(\d+)", types)
                note("frontend/package.json @types/node", match[1] if match else "?")
    if (text := read("frontend/Dockerfile")) is not None:
        for tag in re.findall(r"(?im)^FROM\s+(?:--\S+\s+)*node(\S*)", text):
            match = re.match(r":(\d+)", tag)
            note("frontend/Dockerfile", match[1] if match else "?")
    for path in sorted((root / ".github/workflows").glob("*.yml")):
        # Comments are ignored; a value that is not a plain number (an expression, a file reference) counts as "?", so it
        # cannot hide a drift.
        uncommented = "\n".join(line.split(" #")[0] for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))
        for value in re.findall(r"node-version:\s*['\"]?([^'\",}\s]+)", uncommented):
            match = re.match(r"(\d+)", value)
            note(f"{path.name} setup-node", match[1] if match else "?")
    if (text := read("scripts/readiness/versions.json")) is not None:
        pin = (json.loads(text).get("required") or {}).get("node")
        if pin:
            note("scripts/readiness/versions.json", str(pin))
    majors = {major for values in found.values() for major in values}
    if problems:
        return problems
    if len(majors) > 1 or "?" in majors:
        detail = "; ".join(f"{source} {', '.join(sorted(values))}" for source, values in sorted(found.items()))
        return [f"Node major differs or cannot be read ({detail}); move all of them in one change, using plain numbers"]
    return []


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
    compose = load_rules((root / "infra/core/compose.yml").read_text())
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
    drafting = load_rules((root / "infra/core/invoice-drafts.override.yml").read_text())
    errors.extend(drafting_errors(drafting))
    answers = load_rules((root / "infra/core/answers-local.override.yml").read_text())
    errors.extend(answers_errors(answers))
    childcare = load_rules((root / "infra/core/childcare-model.override.yml").read_text())
    errors.extend(profile_errors("childcare model", CHILDCARE_PROFILE, childcare))
    for path in sorted((root / "infra/core").glob("*.y*ml")):
        strict = path.name in ("compose.yml", *PROFILES)
        loader = load_rules if strict else load_compose
        document = loader(path.read_text())
        errors.extend(scan_errors(path.name, document))
        errors.extend(external_errors(path.name, document))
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
    errors.extend(node_toolchain_errors(root))
    errors.extend(check_master(root))
    return errors


if __name__ == "__main__":
    failures = check()
    for failure in failures:
        print(failure)
    if failures:
        raise SystemExit(1)
    print("Repository policy checks passed")
