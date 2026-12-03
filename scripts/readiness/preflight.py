#!/usr/bin/env python3
"""Read-only readiness check for an Apple Silicon developer host. Standard library only; runs on Python 3.9 or newer.

It changes nothing, downloads nothing, starts no container or model, and reads no credential or .env file.

    python3 scripts/readiness/preflight.py [--phase dev|inference|all] [--json]

Exit status: 0 no failure (warnings possible), 1 at least one FAIL.
"""

import argparse
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
PINS = json.loads((pathlib.Path(__file__).resolve().parent / "versions.json").read_text())
OLLAMA = "http://127.0.0.1:11434"
GIB = 1024**3


def output(*command):
    """Stripped stdout (or stderr) of a command, or None if it is missing, fails or hangs."""
    if shutil.which(command[0]) is None:
        return None
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (done.stdout or done.stderr).strip() if done.returncode == 0 else None


def version_of(text):
    found = re.search(r"\d+\.\d+(\.\d+)?", text or "")
    return found.group(0) if found else None


def matches(found, wanted):
    """True if `found` starts with the pinned components of `wanted` (22 matches 22.9.1, 0.13.4 only 0.13.4)."""
    return bool(found) and found.split(".")[: len(wanted.split("."))] == wanted.split(".")


def result(level, name, detail, fix=""):
    return {"level": level, "name": name, "detail": detail, "fix": fix}


def check_host():
    system, machine = output("uname", "-s"), output("uname", "-m")
    yield result("PASS" if (system, machine) == ("Darwin", "arm64") else "FAIL", "host", f"{system} {machine}", "Apple Silicon macOS is required")
    memory = output("sysctl", "-n", "hw.memsize")
    chip = output("sysctl", "-n", "machdep.cpu.brand_string")
    yield result("PASS" if memory else "WARN", "hardware", f"{chip or 'unknown chip'}, {int(memory) // GIB if memory else 'unknown'} GiB")
    free = shutil.disk_usage(str(ROOT)).free // GIB
    yield result("PASS" if free >= 50 else ("WARN" if free >= 10 else "FAIL"), "disk", f"{free} GiB free", "free space before building or storing models")
    swap = output("sysctl", "-n", "vm.swapusage")
    used = re.search(r"used = ([\d.]+)M", swap or "")
    heavy = bool(used) and float(used.group(1)) > 4096
    yield result("WARN" if heavy or not used else "PASS", "swap", swap or "unknown", "restart before benchmarking" if heavy else "")


def check_tools():
    for name, command in (
        ("git", ("git", "--version")),
        ("python", ("python3.12", "--version")),
        ("uv", ("uv", "--version")),
        ("node", ("node", "--version")),
        ("npm", ("npm", "--version")),
        ("openssl", ("openssl", "version")),
    ):
        text = output(*command)
        if text is None and name == "python":
            # `find` only looks for an interpreter that is already installed; it downloads nothing.
            managed = output("uv", "python", "find", "--no-python-downloads", PINS["required"]["python"])
            text = managed and output(managed, "--version")
        if text is None:
            yield result("FAIL", name, "not found", PINS["install"].get(name, "install it"))
            continue
        found, wanted = version_of(text), PINS["required"].get(name)
        if wanted and not matches(found, wanted):
            yield result("WARN", name, f"{found}, the repository expects {wanted}", PINS["install"].get(name, ""))
        else:
            yield result("PASS", name, found or (text.splitlines() or ["present"])[0])


def check_containers():
    server = output("docker", "version", "--format", "{{.Server.Version}}")
    if server is None:
        yield result("FAIL", "docker", "engine not reachable", "install and start a reviewed Docker runtime")
        return
    yield result("PASS", "docker", f"engine {server}")
    compose = output("docker", "compose", "version", "--short")
    yield result("PASS" if compose else "FAIL", "compose", compose or "not available", "enable Docker Compose v2")
    image = output("docker", "image", "inspect", "--format", "{{.Id}}", PINS["harness_test_image"])
    yield result(
        "PASS" if image else "WARN",
        "harness test image",
        (image or "not present")[:19],
        "" if image else f"explicit manual step: docker pull {PINS['harness_test_image']}",
    )


def check_ports():
    for port in PINS["loopback_ports"]:
        with socket.socket() as probe:
            probe.settimeout(0.5)
            busy = probe.connect_ex(("127.0.0.1", port)) == 0
        yield result("WARN" if busy else "PASS", f"port {port}", "in use" if busy else "free", "another stack may own it; stop nothing blindly" if busy else "")


def local_json(path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(OLLAMA + path, timeout=5) as response:
        return json.loads(response.read())


def cloud_disabled(home):
    try:
        return json.loads((pathlib.Path(home) / ".ollama" / "server.json").read_text()).get("disable_ollama_cloud") is True
    except (OSError, ValueError, AttributeError):
        return False


def listening_addresses(port=11434):
    """The local addresses something listens on for `port`, as lsof reports them. Empty if that cannot be seen."""
    text = output("lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fn")
    return [line[1:].rsplit(":", 1)[0] for line in (text or "").splitlines() if line.startswith("n")]


def check_inference(home=None, fetch=local_json, listening=listening_addresses):
    try:
        version = fetch("/api/version").get("version", "")
        models = fetch("/api/tags").get("models", [])
    except Exception as error:  # any failure means the native runtime is not usable
        yield result("FAIL", "ollama", f"no native server on loopback ({type(error).__name__})", PINS["install"]["ollama"])
        return
    old = tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < tuple(int(p) for p in PINS["ollama_minimum"].split("."))
    yield result("WARN" if old else "PASS", "ollama", f"{version} (native, not in a container)", f"expected at least {PINS['ollama_minimum']}" if old else "")
    addresses = listening()
    local = bool(addresses) and all(a in ("127.0.0.1", "[::1]") for a in addresses)
    yield result(
        "PASS" if local else "FAIL",
        "ollama network",
        ("loopback only" if local else f"listening on {', '.join(sorted(set(addresses)))}") if addresses else "listening address could not be verified",
        "the model server must listen on 127.0.0.1 only: remove OLLAMA_HOST / 'expose to the network', then restart Ollama",
    )
    off = cloud_disabled(home or os.path.expanduser("~"))
    yield result("PASS" if off else "FAIL", "ollama cloud", "disabled" if off else "not shown as disabled", 'set "disable_ollama_cloud": true in ~/.ollama/server.json yourself, then restart Ollama')
    yield result("PASS", "local models", ", ".join(sorted(m.get("name", "?") for m in models)) or "none yet")


def run(phase):
    checks = [check_host(), check_tools()] if phase in ("dev", "all") else [check_host()]
    if phase in ("dev", "all"):
        checks += [check_containers(), check_ports()]
    if phase in ("inference", "all"):
        checks.append(check_inference())
    return [item for group in checks for item in group]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--phase", choices=("dev", "inference", "all"), default="all")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    results = run(args.phase)
    if args.json:
        print(json.dumps(results, indent=1))
    else:
        for item in results:
            line = f"{item['level']:4}  {item['name']}: {item['detail']}"
            print(line + (f"  -> {item['fix']}" if item["fix"] and item["level"] != "PASS" else ""))
    failed = sum(item["level"] == "FAIL" for item in results)
    print(f"{failed} failure(s), {sum(i['level'] == 'WARN' for i in results)} warning(s)", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
