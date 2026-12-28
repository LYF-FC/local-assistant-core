"""Spec 122 O2: the read-only sign-in check the owner runs against the household provider (synthetic only).

``scripts/oidc-provider-check.py`` is driven here against ``scripts/oidc-fake-provider.py`` on loopback TLS with a
throwaway authority. No real provider is contacted. The test plays the person's browser (clicks one link at the fake
provider) and hands the script the address the browser lands on. It proves each of the seven points prints pass, fail
or not checked, that a broken nonce is reported as a failure (the check is never relaxed) and that nothing secret is
printed.
"""

import importlib.util
import io
import re
import socket
import ssl
import threading
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2] / "scripts"
CLIENT_ID = "butler-synthetic-client"
CLIENT_SECRET = "synthetic-oidc-client-secret-0123456789"
REDIRECT = "https://butler.example.test/api/v1/auth/oidc/callback"
pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Rig:
    def __init__(self, issuer, ca):
        self.issuer, self.ca = issuer, ca
        self.checker = load("oidc-provider-check")

    def environment(self, **changes):
        values = {
            "BUTLER_OIDC_ISSUER": self.issuer,
            "BUTLER_OIDC_CLIENT_ID": CLIENT_ID,
            "BUTLER_OIDC_CLIENT_SECRET": CLIENT_SECRET,
            "BUTLER_OIDC_REDIRECT_ORIGIN": "https://butler.example.test",
        }
        values.update(changes)
        return values

    def browser(self, label):
        """The person opens the printed address, clicks one link and copies the address bar."""

        def ask(authorize_url):
            with httpx.Client(verify=ssl.create_default_context(cafile=str(self.ca))) as client:
                page = client.get(authorize_url)
                link = re.search(r'href="([^"]+)">' + re.escape(label) + "</a>", page.text)
                assert link, label
                hop = client.get(
                    self.issuer + link.group(1).replace("&amp;", "&"), follow_redirects=False
                )
                return hop.headers["location"]

        return ask

    def run(self, *arguments, label=None, environment=None, trust=True):
        out = io.StringIO()
        argv = list(arguments)
        if label:
            argv.append("--sign-in")
        if trust:
            argv += ["--test-ca-file", str(self.ca)]
        code = self.checker.main(
            argv, environment or self.environment(), self.browser(label) if label else None, out
        )
        text = out.getvalue()
        lines = {}
        for line in text.splitlines():
            found = re.match(r"^(\d)\. (pass|fail|not checked)\b", line)
            if found:
                lines[int(found.group(1))] = found.group(2)
        return code, lines, text


@pytest.fixture
def rig(tmp_path):
    module = load("oidc-fake-provider")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    settings = module.Settings(
        {
            "FAKE_IDP_ISSUER": f"https://localhost:{port}",
            "FAKE_IDP_PORT": str(port),
            "FAKE_IDP_CLIENT_ID": CLIENT_ID,
            "FAKE_IDP_CLIENT_SECRET": CLIENT_SECRET,
            "FAKE_IDP_REDIRECT_URI": REDIRECT,
            "FAKE_IDP_PKI_DIR": str(tmp_path),
        }
    )
    pem = module.make_pki(settings.host, tmp_path)
    (tmp_path / "ca.crt.tmp").replace(tmp_path / "ca.crt")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(pem))
    server = module.ThreadingHTTPServer(
        ("127.0.0.1", port), module.make_handler(module.Provider(settings))
    )
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield Rig(settings.issuer, tmp_path / "ca.crt")
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


GOOD = "Continue as Synthetic Parent A"


def test_a_sound_provider_passes_every_point_it_can_check(rig):
    code, lines, text = rig.run(label=GOOD)
    assert lines == {
        1: "pass",
        2: "pass",
        3: "pass",
        4: "pass",
        5: "not checked",
        6: "not checked",
        7: "pass",
    }
    assert code == 0 and "no point failed" in text


def test_without_a_sign_in_only_the_discovery_points_are_checked(rig):
    code, lines, _ = rig.run()
    assert lines == {
        1: "pass",
        2: "pass",
        3: "not checked",
        4: "not checked",
        5: "not checked",
        6: "not checked",
        7: "not checked",
    }
    assert code == 0


def test_a_missing_or_wrong_nonce_is_a_failure_never_a_pass(rig):
    code, lines, _ = rig.run(label="Continue as Synthetic Parent A with a wrong nonce")
    assert lines[3] == "fail" and code == 1


def test_a_token_for_another_client_fails_point_four(rig):
    code, lines, _ = rig.run(label="Continue as Synthetic Parent A with a wrong audience")
    assert lines[4] == "fail" and lines[3] == "pass" and code == 1


def test_an_issuer_that_differs_by_one_character_fails_point_one(rig):
    environment = rig.environment(BUTLER_OIDC_ISSUER=rig.issuer + "/")
    code, lines, _ = rig.run(environment=environment)
    assert lines[1] == "fail" and code == 1


def test_a_wrong_client_secret_fails_point_seven(rig):
    environment = rig.environment(BUTLER_OIDC_CLIENT_SECRET="synthetic-wrong-secret-9876543210")
    code, lines, _ = rig.run(label=GOOD, environment=environment)
    assert lines[7] == "fail" and lines[3] == "not checked" and code == 1


def test_an_authority_the_public_does_not_trust_fails_point_six(rig):
    code, lines, _ = rig.run(trust=False)
    assert lines[6] == "fail" and code == 1
    assert lines[1] == lines[2] == "not checked"


def test_a_return_address_from_another_sign_in_is_not_accepted(rig):
    def other(authorize_url):
        return REDIRECT + "?code=synthetic-code&state=synthetic-state-from-another-run"

    out = io.StringIO()
    code = rig.checker.main(
        ["--sign-in", "--test-ca-file", str(rig.ca)], rig.environment(), other, out
    )
    assert re.search(r"^3\. not checked", out.getvalue(), re.MULTILINE) and code == 0


def test_nothing_secret_is_ever_printed(rig):
    seen = []
    for label in (GOOD, "Continue as Synthetic Parent A with a wrong nonce"):
        _, _, text = rig.run(label=label)
        seen.append(text)
    everything = "\n".join(seen)
    for forbidden in (CLIENT_SECRET, "synthetic-subject", "Synthetic Parent", "eyJ"):
        assert forbidden not in everything
    assert not re.search(r"(code|state|nonce|access_token|id_token)=", everything)


def test_missing_settings_stop_with_a_usage_error_and_no_network(rig):
    out = io.StringIO()
    code = rig.checker.main([], {}, None, out)
    assert code == 2 and "BUTLER_OIDC_ISSUER" in out.getvalue()


def test_the_script_never_contacts_anything_but_the_configured_provider():
    source = (ROOT / "oidc-provider-check.py").read_text()
    assert (
        urlsplit(REDIRECT).netloc not in source
    )  # the redirect address is only printed, never fetched
    assert "follow_redirects=False" in source and "trust_env=False" in source
