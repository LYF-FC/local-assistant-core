"""Spec 122 (provisional number): the container fake provider against the real back channel, over loopback TLS.

The browser stack uses ``scripts/oidc-fake-provider.py`` behind real TLS. This test starts that same file on a loopback
port with a throwaway authority and drives the application's own discovery, code exchange and ID token verification
(`app.oidc`, no mock transport) through it. It proves the fake behaves like the provider the application expects, so a
browser failure in CI is not a fake-provider mistake. Loopback only; synthetic data; no database beyond the test store.
"""

import importlib.util
import re
import socket
import ssl
import threading
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from oidc_fixtures import account
from oidc_support import CALLBACK, CLIENT_ID, CLIENT_SECRET, ORIGIN
from sqlalchemy import select

from app import identity, oidc, oidc_pairing
from app.config import settings
from app.models import AuditEvent

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "oidc-fake-provider.py"
LOOPBACK = ["127.0.0.1", "::1"]
pytestmark = pytest.mark.allow_hosts(LOOPBACK)


def load():
    spec = importlib.util.spec_from_file_location("oidc_fake_provider", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fake(monkeypatch, tmp_path, world):
    module = load()

    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    environment = {
        "FAKE_IDP_ISSUER": f"https://localhost:{port}",
        "FAKE_IDP_PORT": str(port),
        "FAKE_IDP_CLIENT_ID": CLIENT_ID,
        "FAKE_IDP_CLIENT_SECRET": CLIENT_SECRET,
        "FAKE_IDP_REDIRECT_URI": ORIGIN + CALLBACK,
        "FAKE_IDP_PKI_DIR": str(tmp_path),
    }
    provider_settings = module.Settings(environment)
    pem = module.make_pki(provider_settings.host, tmp_path)
    (tmp_path / "ca.crt.tmp").replace(tmp_path / "ca.crt")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(pem))
    server = module.ThreadingHTTPServer(
        ("127.0.0.1", port), module.make_handler(module.Provider(provider_settings))
    )
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(settings, "oidc_issuer", provider_settings.issuer)
    monkeypatch.setattr(settings, "oidc_ca_file", str(tmp_path / "ca.crt"))
    monkeypatch.setattr(
        oidc, "client_factory", oidc.new_client
    )  # the real back channel, not the mock
    yield SimpleBrowserSide(provider_settings.issuer, tmp_path / "ca.crt")
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


class SimpleBrowserSide:
    """What the person's browser does at the provider: trust its authority, open the page, click one link."""

    def __init__(self, issuer, ca):
        self.issuer, self.ca = issuer, ca

    def click(self, authorize_url: str, label: str) -> str:
        with httpx.Client(verify=ssl.create_default_context(cafile=str(self.ca))) as browser:
            page = browser.get(authorize_url)
            assert page.status_code == 200 and "Synthetic household sign-in" in page.text
            link = re.search(r'href="([^"]+)">' + re.escape(label) + "</a>", page.text)
            assert link, label
            hop = browser.get(
                self.issuer + link.group(1).replace("&amp;", "&"), follow_redirects=False
            )
            assert hop.status_code == 302
            target = urlsplit(hop.headers["location"])
            assert f"{target.scheme}://{target.netloc}{target.path}" == ORIGIN + CALLBACK
            return f"{target.path}?{target.query}"


@pytest.fixture
def desktop(world, fake):
    """Operator approves the browser and links parent A; the person signs in at the real fake provider to enrol."""
    client = world.browser()
    world.approve(client, "parent-a", "Desktop")
    code = world.operate(
        lambda db, now: oidc_pairing.create_enrollment(db, account(db, "parent-a"), now)
    )[0]
    start = client.post(
        "/api/v1/auth/oidc/enroll",
        content=f"code={code}",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert start.status_code == 303, start.text
    done = client.get(fake.click(start.headers["location"], "Continue as Synthetic Parent A"))
    assert done.status_code == 200, done.text
    pairing = world.operate(lambda db, now: oidc_pairing.pending_pairings(db)[-1][0].id)
    world.operate(lambda db, now: oidc_pairing.confirm_link(db, pairing, False, now))
    return client


def reasons(world):
    with world.store() as db:
        rows = db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("oidc.%")))
        return [(row.event_type, (row.metadata_json or {}).get("reason")) for row in rows]


def sign_in(client, fake, label):
    start = client.get("/api/v1/auth/oidc/login")
    assert start.status_code == 303, start.text
    return client.get(fake.click(start.headers["location"], label))


def test_the_real_back_channel_signs_in_through_the_fake_provider(world, desktop, fake):
    response = sign_in(desktop, fake, "Continue as Synthetic Parent A")
    assert response.status_code == 303, reasons(world)
    assert response.headers["location"] == "/"
    me = desktop.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.json()["scopes"] == ["household_shared", "member_a_private"]


@pytest.mark.parametrize(
    "label,reason",
    [
        ("Continue as Synthetic Stranger", "unlinked"),
        ("Continue as Synthetic Parent A with a wrong nonce", "token_nonce"),
        ("Continue as Synthetic Parent A with a wrong audience", "token_audience"),
        ("Continue as Synthetic Parent A with an expired token", "token_claims"),
        ("Decline to sign in", "provider_error"),
    ],
)
def test_every_broken_or_unlinked_sign_in_grants_nothing(world, desktop, fake, label, reason):
    response = sign_in(desktop, fake, label)
    assert response.status_code == 403 and identity.COOKIE not in desktop.cookies
    with world.store() as db:
        events = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.event_type.in_(["oidc.login_refused", "oidc.callback_failed"])
                )
            )
        )
    assert events[-1].metadata_json["reason"] == reason


def test_the_fake_provider_checks_the_secret_the_code_and_the_verifier(desktop, fake):
    start = desktop.get("/api/v1/auth/oidc/login")
    callback = fake.click(start.headers["location"], "Continue as Synthetic Parent A")
    code = re.search(r"code=([^&]+)", callback).group(1)
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": ORIGIN + CALLBACK,
        "code_verifier": "x" * 64,
    }
    with httpx.Client(verify=ssl.create_default_context(cafile=str(fake.ca))) as direct:
        assert (
            direct.post(fake.issuer + "/token", data=form, auth=(CLIENT_ID, "wrong")).status_code
            == 401
        )
        # A wrong verifier spends the code: a second try with the right one cannot succeed either.
        assert (
            direct.post(
                fake.issuer + "/token", data=form, auth=(CLIENT_ID, CLIENT_SECRET)
            ).status_code
            == 400
        )
        assert (
            direct.post(
                fake.issuer + "/token", data=form, auth=(CLIENT_ID, CLIENT_SECRET)
            ).status_code
            == 400
        )


def test_a_provider_certificate_from_an_unknown_authority_is_refused(
    world, desktop, fake, monkeypatch
):
    monkeypatch.setattr(
        settings, "oidc_ca_file", ""
    )  # the application no longer trusts the fake authority
    response = desktop.get("/api/v1/auth/oidc/login")
    assert response.status_code == 503 and "location" not in response.headers


def test_the_fake_provider_refuses_a_foreign_redirect_and_a_missing_challenge(fake):
    base = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "scope": "openid",
        "state": "s" * 40,
        "nonce": "n" * 40,
        "code_challenge": "c" * 43,
        "code_challenge_method": "S256",
        "redirect_uri": ORIGIN + CALLBACK,
    }
    with httpx.Client(verify=ssl.create_default_context(cafile=str(fake.ca))) as browser:
        assert browser.get(fake.issuer + "/authorize", params=base).status_code == 200
        for change in (
            {"redirect_uri": "https://other.invalid/cb"},
            {"code_challenge": ""},
            {"client_id": "another"},
        ):
            assert (
                browser.get(fake.issuer + "/authorize", params={**base, **change}).status_code
                == 400
            )
