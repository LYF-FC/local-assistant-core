"""Spec 127: prove external access on the disposable container stack, playing the household reverse proxy and a phone.

Called by scripts/test-containers.sh only. Certificates are always verified: Butler's and the fake provider's, each
against its own throwaway authority. Like the household proxy, the connection to Butler names no host in TLS.
"""

import http.client
import json
import os
import re
import socket
import ssl
import subprocess
import sys
from urllib.parse import urlencode, urljoin, urlsplit

HOST = "butler.example.test"
EXTERNAL = "https://" + HOST
LOCAL = os.environ["BUTLER_AUTH_ORIGIN"]
SECRET = os.environ["BUTLER_PROXY_SECRET"]
PASSWORD = "synthetic-browser-password-only-0123456789"
OIDC = "/api/v1/auth/oidc/"
COMPOSE = ["docker", "compose"]
for name in ("compose", "external-access.override", "external-access-synthetic.override"):
    COMPOSE += ["-f", f"infra/core/{name}.yml"]


def send(port, host, authority, method, path, headers, body=None, *, named=True):
    """One verified HTTPS request. The household proxy names no host in TLS (``named=False``); a browser always does."""
    name = host.split(":")[0]
    context = ssl.create_default_context(cafile=authority)
    context.check_hostname = named  # unnamed: the chain is still verified, and the name is compared below
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        plain = socket.create_connection(("127.0.0.1", port), 30)
        connection.sock = context.wrap_socket(plain, server_hostname=name if named else None)
        names = [value for _, value in connection.sock.getpeercert()["subjectAltName"]]
        assert name in names, names
        connection.request(method, path, body=body, headers={"Host": host, **headers})
        response = connection.getresponse()
        return response.status, response.headers, response.read().decode()
    finally:
        connection.close()


class Browser:
    """A cookie jar behind the reverse proxy (or, with ``local``, on the Mac itself)."""

    def __init__(self, visitor="203.0.113.10", local=False):
        self.visitor, self.local, self.jar = visitor, local, {}

    def call(self, method, path, body=None, *, form=False, origin=None, proxy=None):
        own = LOCAL if self.local else EXTERNAL
        headers = {} if self.local else {"X-Butler-Proxy": SECRET, "X-Butler-Client": self.visitor}
        if proxy is not None:
            headers = proxy
        if self.jar:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.jar.items())
        if method == "POST":
            headers["Origin"] = origin or own
            headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
            body = urlencode(body or {}) if form else json.dumps(body or {})
        port = int(os.environ["BUTLER_HTTPS_PORT" if self.local else "BUTLER_LAN_PORT"])
        host = urlsplit(own).netloc
        status, received, text = send(port, host, os.environ["BUTLER_CI_CA_FILE"], method, path, headers, body, named=self.local)
        for cookie in received.get_all("Set-Cookie") or []:
            key, _, value = cookie.split(";")[0].partition("=")
            self.jar.pop(key, None)
            if value.strip('"'):
                self.jar[key] = value
        return status, received, text


def expect(what, actual, wanted):
    if actual != wanted:
        sys.exit(f"external access: {what}: expected {wanted!r}, got {actual!r}")
    print(f"external access: {what}", flush=True)


def operate(*arguments):
    command = ["run", "--rm", "-T", "--no-deps", "migrate", "python", "-m", "app.oidc_admin", "--environment", "test"]
    return subprocess.run([*COMPOSE, *command, *arguments], check=True, capture_output=True, text=True).stdout


def provider(browser, start):
    """The person's own visit to the provider, then back to Butler through the reverse proxy."""
    status, headers, text = start
    expect("Butler sends the person to the provider", status, 303)
    target = headers["Location"]
    authority, host = os.environ["BUTLER_OIDC_PROVIDER_CA"], urlsplit(target).netloc
    path = target.split(host, 1)[1]
    status, _, text = send(19443, host, authority, "GET", path, {})
    expect("the provider accepts the request", status, 200)
    link = re.search(r'href="([^"]+)">Continue as Synthetic Parent A</a>', text)[1].replace("&amp;", "&")
    status, headers, _ = send(19443, host, authority, "GET", urlsplit(urljoin(target, link)).path + "?" + link.split("?")[1], {})
    back = headers["Location"]
    expect("the provider returns to the external address", back.split("?")[0], EXTERNAL + OIDC + "callback")
    return browser.call("GET", back[len(EXTERNAL) :])


def main():
    phone, mac = Browser(), Browser(local=True)
    good = {"X-Butler-Proxy": SECRET, "X-Butler-Client": "203.0.113.10"}
    for what, headers in (
        ("no proxy headers", {}),
        ("a wrong secret", {**good, "X-Butler-Proxy": "0" * 64}),
        ("the secret with one character missing", {**good, "X-Butler-Proxy": SECRET[:-1]}),
        ("no visitor address", {"X-Butler-Proxy": SECRET}),
        ("a list of visitor addresses", {**good, "X-Butler-Client": "203.0.113.10, 10.0.0.1"}),
        ("an impossible IPv4 address", {**good, "X-Butler-Client": "999.1.1.1"}),
        ("a partial IPv4 address", {**good, "X-Butler-Client": "203.0.113"}),
        ("bare punctuation", {**good, "X-Butler-Client": "..."}),
        ("a host name", {**good, "X-Butler-Client": "localhost"}),
    ):
        for path in ("/", "/health", "/api/v1/health"):
            expect(f"{what} is refused on {path}", phone.call("GET", path, proxy=dict(headers))[0], 403)
    expect("the reverse proxy reaches the page", phone.call("GET", "/")[0], 200)

    status, _, text = phone.call("GET", OIDC + "status")
    expect("the external page offers provider sign-in only", (status, json.loads(text)), (200, {"enabled": True, "browser": "unknown", "local_sign_in": False}))
    expect("the local page does not offer provider sign-in", mac.call("GET", OIDC + "status")[0], 403)
    broken = {**good, "X-Butler-Client": ":::"}  # the shape of IPv6, but not an address: the application refuses it
    expect("a malformed IPv6 address is refused", phone.call("GET", OIDC + "status", proxy=broken)[0], 403)
    for address in ("2001:db8::7", "::ffff:203.0.113.9", "2001:db8:1:2:3:4:5:6"):
        expect(f"the address form of {address} is accepted", Browser(address).call("GET", OIDC + "status")[0], 200)
    login = {"slug": "oidc-parent-a", "password": PASSWORD}
    expect("a correct password is refused from outside", phone.call("POST", "/api/v1/auth/login", login)[0], 403)
    expect("the same password works on the Mac", mac.call("POST", "/api/v1/auth/login", login)[0], 200)
    expect("a local origin is refused outside", phone.call("POST", "/api/v1/auth/session", origin=LOCAL)[0], 403)
    expect("an external origin is refused locally", mac.call("POST", "/api/v1/auth/session", origin=EXTERNAL)[0], 403)

    status, _, text = phone.call("POST", OIDC + "browser", form=True)
    code = re.search(r"<strong>([A-Z0-9]{8})</strong>", text)[1]
    operate("approve-browser", "--code", code, "--slug", "oidc-parent-a", "--label", "Synthetic phone")
    enrolment = re.search(r"code (\S+)", operate("enroll", "--slug", "oidc-parent-a"))[1]
    status, _, text = provider(phone, phone.call("POST", OIDC + "enroll", {"code": enrolment}, form=True))
    expect("the pairing is recorded", (status, "Pairing recorded" in text), (200, True))
    pairing = re.search(r"enrollment (\S+) account oidc-parent-a ", operate("pairings"))[1]
    operate("confirm-link", "--enrollment", pairing)
    status, headers, _ = provider(phone, phone.call("GET", OIDC + "login"))
    expect("the sign-in opens a session", (status, headers["Location"]), (303, "/"))
    status, _, text = phone.call("POST", "/api/v1/auth/session")
    expect("the session belongs to the parent", (status, json.loads(text)["user"]["display_name"]), (200, "Synthetic Parent A"))
    expect("the session cookie means nothing without the proxy", phone.call("GET", "/api/v1/auth/me", proxy={})[0], 403)

    stranger, neighbour = Browser("198.51.100.1"), Browser("198.51.100.2")
    codes = [stranger.call("GET", OIDC + "status")[0] for _ in range(31)]
    expect("one visitor is limited", (codes[0], codes[-1]), (200, 429))
    expect("another visitor is not", neighbour.call("GET", OIDC + "status")[0], 200)

    probe = (
        "import socket\n"
        "for target in (('172.29.249.5', 19443), ('1.1.1.1', 443)):\n"
        "    try: socket.create_connection(target, 3)\n"
        "    except OSError: continue\n"
        "    raise SystemExit('reached ' + target[0])\n"
    )
    direct = subprocess.run([*COMPOSE, "exec", "-T", "api", "python", "-c", probe], capture_output=True, text=True, check=False)
    expect("the API reaches the provider only through the relay", (direct.returncode, direct.stderr), (0, ""))
    logs = subprocess.run([*COMPOSE, "logs", "--no-color", "api", "caddy", "provider_relay"], check=True, capture_output=True, text=True).stdout
    expect("the proxy secret is in no log", SECRET in logs, False)


if __name__ == "__main__":
    main()
