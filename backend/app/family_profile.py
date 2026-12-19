"""The one closed family-installation profile for real folder filing (spec 117).

``family_alpha`` is not a general production mode: it opens only the Spec 114 family-alpha folder filing,
and only when the mode, the marked root's identity and an empty hash list are all configured explicitly.
Every other development/test-only feature keeps its own guard and stays closed there. Reads configuration
only; nothing a request, a role or a file can carry changes it.
"""

from uuid import UUID

from app.config import settings

FAMILY_ENV = "family_alpha"
PILOT_ENVIRONMENTS = frozenset({"development", "test"})
FAMILY_MODE = (
    "family_alpha"  # same text as filing.MODE_ALPHA; compared raw so there is no import cycle
)


def is_family():
    return settings.env == FAMILY_ENV


def _root_id_configured():
    value = settings.filing_folder_root_id or ""
    try:
        parsed = UUID(value)
    except ValueError:
        return False
    return parsed.int != 0 and str(parsed) == value


def folder_environment_ok():
    """Whether this process's environment may take part in folder filing at all (never grants by itself)."""
    if settings.env in PILOT_ENVIRONMENTS:
        return True
    if settings.env != FAMILY_ENV:
        return False
    return (
        settings.filing_folder_mode == FAMILY_MODE
        and _root_id_configured()
        and not (settings.filing_folder_allowed_sha256 or "").strip(", ")
    )
