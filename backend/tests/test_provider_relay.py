"""Spec 127: the relay forwards to one configured private address, within bounds, and accepts no other setting."""

import asyncio

import pytest

from app import provider_relay as relay

pytestmark = pytest.mark.allow_hosts(["127.0.0.1"])  # loopback servers of this file only

GOOD = {
    "BUTLER_OIDC_ISSUER": "https://sso.example.test/webman/sso",
    "BUTLER_PROVIDER_HOST": "sso.example.test",
    "BUTLER_PROVIDER_ADDRESS": "192.168.1.20:443",
}


def test_the_route_comes_from_the_settings():
    assert relay.configured(GOOD) == relay.Route("sso.example.test", 443, "192.168.1.20", 443)
    other = {**GOOD, "BUTLER_OIDC_ISSUER": "https://sso.example.test:5001"}
    assert relay.configured(other).port == 5001


@pytest.mark.parametrize(
    "change",
    [
        {"BUTLER_OIDC_ISSUER": "http://sso.example.test"},
        {"BUTLER_OIDC_ISSUER": ""},
        {"BUTLER_PROVIDER_HOST": "other.example.test"},
        {"BUTLER_PROVIDER_ADDRESS": ""},
        {"BUTLER_PROVIDER_ADDRESS": "192.168.1.20"},
        {"BUTLER_PROVIDER_ADDRESS": "sso.example.test:443"},
        {"BUTLER_PROVIDER_ADDRESS": "192.168.1.20:0"},
        {"BUTLER_PROVIDER_ADDRESS": "192.168.1.20:70000"},
        {"BUTLER_PROVIDER_ADDRESS": "8.8.8.8:443"},
        {"BUTLER_PROVIDER_ADDRESS": "127.0.0.1:443"},
        {"BUTLER_PROVIDER_ADDRESS": "169.254.169.254:80"},
        {"BUTLER_PROVIDER_ADDRESS": "0.0.0.0:443"},
    ],
)
def test_any_other_target_is_refused_without_repeating_the_value(change):
    with pytest.raises(ValueError, match="must be") as refused:
        relay.configured({**GOOD, **change})
    assert not any(value and value in str(refused.value) for value in change.values())


def through(answer, conversation):
    """Run one conversation through a relay whose target is a local server that runs `answer`."""

    async def scenario():
        target = await asyncio.start_server(answer, "127.0.0.1", 0)
        port = target.sockets[0].getsockname()[1]
        subject = relay.Relay(relay.Route("unused", 0, "127.0.0.1", port))
        front = await asyncio.start_server(subject.handle, "127.0.0.1", 0)
        try:
            return await conversation(front.sockets[0].getsockname()[1], subject)
        finally:
            front.close()
            target.close()

    return asyncio.run(asyncio.wait_for(scenario(), 10))


async def echo(reader, writer):
    writer.write(b"answer:" + await reader.read())
    await writer.drain()
    writer.close()


async def ask(port, content):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(content)
    writer.write_eof()
    try:
        return await reader.read()
    except ConnectionError:
        return b""
    finally:
        writer.close()


def test_bytes_pass_unchanged_in_both_directions(capsys):
    content = bytes(range(256)) * 200
    assert (
        through(echo, lambda port, _: ask(port, content + b"private"))
        == b"answer:" + content + b"private"
    )
    assert "private" not in capsys.readouterr().out


def test_a_connection_that_sends_too_much_is_closed(monkeypatch):
    monkeypatch.setattr(relay, "BYTES_EACH_WAY", 1000)
    assert not through(echo, lambda port, _: ask(port, b"x" * 5000)).startswith(
        b"answer:" + b"x" * 1001
    )


def test_a_silent_connection_ends_and_frees_its_place(monkeypatch):
    monkeypatch.setattr(relay, "LIFETIME_SECONDS", 0.2)

    async def silent(reader, writer):
        await reader.read()
        writer.close()

    async def conversation(port, subject):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        assert await reader.read() == b""
        writer.close()
        await asyncio.sleep(0.05)
        return subject.open

    assert through(silent, conversation) == 0


def test_connections_over_the_limit_are_refused(monkeypatch):
    monkeypatch.setattr(relay, "CONNECTIONS", 1)

    async def conversation(port, subject):
        _, first = await asyncio.open_connection("127.0.0.1", port)
        while not subject.open:
            await asyncio.sleep(0.01)
        refused = await ask(port, b"second")
        first.close()
        return refused

    assert through(echo, conversation) == b""
