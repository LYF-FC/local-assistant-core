"""Spec 127: check the external access settings of a private .env file before starting. Reads one file, prints no value.

  python3 scripts/external-access-config.py .env
"""

import ipaddress
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

HOST = re.compile(r"(?=.{4,253}$)[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")


def read(text):
    values = {}
    for line in text.splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and not name.startswith("#"):
            values[name.strip()] = value.strip().strip("'\"")
    return values


def home_address(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return ip.is_private and not (ip.is_loopback or ip.is_link_local or ip.is_unspecified)


def problems(values):
    get = lambda name: values.get(name, "")  # noqa: E731
    found = []

    def need(good, message):
        if not good:
            found.append(message)

    need(HOST.fullmatch(get("BUTLER_EXTERNAL_HOST")), "BUTLER_EXTERNAL_HOST: a host name in lower case, without https:// or a port")
    need(re.fullmatch(r"[0-9a-f]{64}", get("BUTLER_PROXY_SECRET")), "BUTLER_PROXY_SECRET: exactly 64 characters from `openssl rand -hex 32`")
    need(home_address(get("BUTLER_LAN_ADDRESS")), "BUTLER_LAN_ADDRESS: this computer's fixed address on the home network")
    need(get("BUTLER_OIDC_ENABLED") == "true", "BUTLER_OIDC_ENABLED: must be true")
    issuer = urlsplit(get("BUTLER_OIDC_ISSUER"))
    need(issuer.scheme == "https" and issuer.hostname, "BUTLER_OIDC_ISSUER: an https address")
    need(issuer.hostname and get("BUTLER_PROVIDER_HOST") == issuer.hostname, "BUTLER_PROVIDER_HOST: the host name inside BUTLER_OIDC_ISSUER")
    address, _, port = get("BUTLER_PROVIDER_ADDRESS").rpartition(":")
    need(home_address(address) and re.fullmatch(r"[1-9][0-9]{0,4}", port) and int(port) < 65536, "BUTLER_PROVIDER_ADDRESS: <home network address>:<port> of the sign-in service")
    need(get("BUTLER_OIDC_CLIENT_ID"), "BUTLER_OIDC_CLIENT_ID: missing")
    need(get("BUTLER_OIDC_CLIENT_SECRET"), "BUTLER_OIDC_CLIENT_SECRET: missing")
    need(get("BUTLER_OIDC_REDIRECT_ORIGIN") in ("", "https://" + get("BUTLER_EXTERNAL_HOST")), "BUTLER_OIDC_REDIRECT_ORIGIN: leave it blank")
    return found


def main(argv):
    if len(argv) != 2 or not Path(argv[1]).is_file():
        print("usage: external-access-config.py <private .env file>", file=sys.stderr)
        return 2
    found = problems(read(Path(argv[1]).read_text()))
    for problem in found:
        print("- " + problem)
    print("Not ready" if found else "Settings are consistent")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
