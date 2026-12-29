"""Keep authentication callback credentials out of access logs (spec 122, provisional number).

The provider returns the one-time authorization code and the state in the query string of
``/api/v1/auth/oidc/callback``. uvicorn's access log writes the request target, so the query would land in the
deployment's logs. This filter, attached to the access logger, rewrites the target of any authentication path so only
the path is logged. It changes the logged text only; the request is untouched.
"""

import logging
from urllib.parse import urlsplit

PROTECTED_PREFIX = "/api/v1/auth/"
ACCESS_LOGGER = "uvicorn.access"
REDACTED = "?[redacted]"


def redact_target(target: str) -> str:
    """Drop the query and fragment of an authentication request target; leave every other target alone."""
    path = urlsplit(target).path if "?" in target or "#" in target else target
    if path.startswith(PROTECTED_PREFIX) and path != target:
        return path + REDACTED
    return target


class RedactAuthQuery(logging.Filter):
    """uvicorn access records carry (client, method, target, http version, status) in ``args``."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (*args[:2], redact_target(args[2]), *args[3:])
        return True


def install(logger_name: str = ACCESS_LOGGER) -> None:
    logger = logging.getLogger(logger_name)
    if not any(isinstance(item, RedactAuthQuery) for item in logger.filters):
        logger.addFilter(RedactAuthQuery())
