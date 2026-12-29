"""Spec 127 relay: the API's only route to the household sign-in service, and to nothing else.

The API stays on internal networks. This process alone also joins a host-facing network. On the internal side it
answers under the provider's own host name, and it copies bytes to one fixed private address. TLS runs end to end
between the API and the provider, so this process sees no secret and the API still checks the provider's certificate.
It uses only the standard library, takes no address from a caller, and logs no content.
"""

import asyncio
import ipaddress
import os
import sys
from dataclasses import dataclass
from urllib.parse import urlsplit

CONNECTIONS = 16
CONNECT_SECONDS = 4.0
LIFETIME_SECONDS = 20.0
BYTES_EACH_WAY = 1024 * 1024
CHUNK = 16384


@dataclass(frozen=True)
class Route:
    host: str
    port: int
    address: str
    target_port: int


def configured(environ) -> Route:
    """The one route, or a ValueError that names the setting and not its value."""
    issuer = urlsplit(environ.get("BUTLER_OIDC_ISSUER", ""))
    if issuer.scheme != "https" or not issuer.hostname:
        raise ValueError("BUTLER_OIDC_ISSUER must be an HTTPS address")
    if environ.get("BUTLER_PROVIDER_HOST", "") != issuer.hostname:
        raise ValueError("BUTLER_PROVIDER_HOST must be the host name of BUTLER_OIDC_ISSUER")
    target = environ.get("BUTLER_PROVIDER_ADDRESS", "")
    address, separator, port = target.rpartition(":")
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        raise ValueError("BUTLER_PROVIDER_ADDRESS must be <IPv4 address>:<port>") from None
    if not separator or not port.isascii() or not port.isdigit() or not 1 <= int(port) <= 65535:
        raise ValueError("BUTLER_PROVIDER_ADDRESS must be <IPv4 address>:<port>")
    if not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        raise ValueError("BUTLER_PROVIDER_ADDRESS must be an address of the home network")
    return Route(issuer.hostname, issuer.port or 443, str(ip), int(port))


async def copy(reader, writer) -> None:
    total = 0
    while chunk := await reader.read(CHUNK):
        total += len(chunk)
        if total > BYTES_EACH_WAY:
            raise ValueError("Bounded connection")
        writer.write(chunk)
        await writer.drain()
    if writer.can_write_eof():
        writer.write_eof()


class Relay:
    def __init__(self, route: Route):
        self.route = route
        self.open = 0

    async def handle(self, reader, writer) -> None:
        if self.open >= CONNECTIONS:
            print("provider-relay busy", flush=True)
            writer.close()
            return
        self.open += 1
        outcome, upstream = "closed", None
        try:
            async with asyncio.timeout(LIFETIME_SECONDS):
                async with asyncio.timeout(CONNECT_SECONDS):
                    back, upstream = await asyncio.open_connection(
                        self.route.address, self.route.target_port
                    )
                async with asyncio.TaskGroup() as both:
                    both.create_task(copy(reader, upstream))
                    both.create_task(copy(back, writer))
        except* (OSError, TimeoutError, ValueError):
            outcome = "failed" if upstream else "unreachable"
        finally:
            self.open -= 1
            for end in (writer, upstream):
                if end is not None:
                    end.close()
            print(f"provider-relay {outcome}", flush=True)


async def serve(route: Route) -> None:
    # The provider's name resolves to this container's internal address only, so nothing listens on the other network.
    server = await asyncio.start_server(Relay(route).handle, route.host, route.port)
    async with server:
        await server.serve_forever()


def main() -> int:
    try:
        route = configured(os.environ)
    except ValueError as error:
        print(f"provider-relay refused: {error}", file=sys.stderr)
        return 2
    asyncio.run(serve(route))
    return 0


if __name__ == "__main__":
    sys.exit(main())
