import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

from app.local_answer_transport import (
    ANSWER_RELAY_URL,
    INVOICE_RELAY_URL,
    LOCAL_HOSTS,
    answer_option,
    answer_trial,
    invoice_option,
    invoice_trial,
)


def local_runtime_address(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in LOCAL_HOSTS
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("Only the approved local runtime address is supported")
    return value.rstrip("/")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BUTLER_", extra="ignore", hide_input_in_errors=True
    )

    env: Literal["development", "test", "family_alpha", "staging", "production"] = "development"
    postgres_db: str = "butler"
    postgres_user: str = "butler"
    postgres_password: SecretStr
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    ollama_url: str = "http://host.docker.internal:11434"
    auth_origin: str = "https://localhost:8443"
    # Spec 127: the one address used from outside the home. Blank keeps `auth_origin` as the only accepted origin.
    # When set, this origin signs in with the provider only and `auth_origin` with the password only.
    external_origin: str = ""
    speech_enabled: bool = False
    speech_model: str = "phonon:40m-multilingual"
    speech_voice: str = "default"
    app_version: str = "0.1.0-dev"
    work_synthetic_adapter_enabled: bool = False
    work_draft_review_enabled: bool = False
    work_draft_confirmation_enabled: bool = False
    work_context_preview_enabled: bool = False
    work_synthetic_capture_enabled: bool = False
    work_note_changes_enabled: bool = False
    work_notes_interface_enabled: bool = False
    work_notes_export_enabled: bool = False
    work_synthetic_secret_directory: Path | None = None
    calendar_synthetic_directory: Path | None = None
    calendar_lease_seconds: int = 120
    calendar_fetch_timeout_seconds: float = 30.0
    document_archive_directory: Path | None = None
    filing_synthetic_ledger_directory: Path | None = None
    # Spec 081 synthetic local-folder pilot. The API only needs the id and the allowlist; the worker the root.
    filing_folder_root: Path | None = None
    filing_folder_root_id: str | None = None
    filing_folder_allowed_sha256: str = ""
    # Spec 114: "pilot" (default, the allow-list only) or "family_alpha" (adds the separate consent).
    # Any other value is ambiguous and closes the folder.
    filing_folder_mode: str = "pilot"
    filing_folder_label: str = ""
    pdf_socket_directory: Path | None = None
    # Spec 120 (provisional number): isolated background OCR candidate; development and test only.
    ocr_background_enabled: bool = False
    # Spec 122 (provisional number): OIDC sign-in with locally confirmed links. Off by default; the redirect URI is
    # the exact callback path on BUTLER_OIDC_REDIRECT_ORIGIN, or on BUTLER_AUTH_ORIGIN while that is blank. The request
    # guard keeps accepting only BUTLER_AUTH_ORIGIN; this setting never widens what the application accepts.
    oidc_enabled: bool = False
    oidc_redirect_origin: str = ""
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: SecretStr = SecretStr("")
    oidc_require_pkce: bool = True
    # A private certificate authority file for the provider back channel. Development and test only: the disposable
    # browser stack uses it to trust its fake provider. A real provider with a private authority is an owner decision.
    oidc_ca_file: str = ""
    document_answers_enabled: bool = False
    document_answer_model: str = ""
    document_answer_digest: str = ""
    # Spec 116: the answers task has its own relay address and its own opt-in options. Unset keeps
    # the spec 115 behaviour (BUTLER_OLLAMA_URL, no options, 4 second limit on every call).
    document_answer_url: str = ""
    document_answer_think: bool | None = None
    document_answer_keep_alive_seconds: int | None = None
    document_answer_deadline_seconds: int | None = None
    # Exactly 16384 or 65536 (checked in `answer_trial`); unset keeps 16384.
    document_answer_context_tokens: int | None = None
    # Spec 143: a local model reads what parents write in the childcare journal. Which model is the owner's choice in the
    # settings, not a variable. The address is fixed in the code.
    childcare_model_enabled: bool = False
    # Spec 148 step B: phones may add a text to check with their own key. Off: the routes do not exist for anyone.
    childcare_capture_enabled: bool = False
    # Spec 082 invoice drafting has its own switch and pin; enabling answers never enables it.
    invoice_draft_url: str = "http://host.docker.internal:11434"
    invoice_drafts_enabled: bool = False
    invoice_draft_model: str = ""
    invoice_draft_digest: str = ""
    # Spec 113 opt-in trial options for invoice drafting only; unset keeps the spec 082 behaviour.
    invoice_draft_think: bool | None = None
    invoice_draft_keep_alive_seconds: int | None = None
    invoice_draft_deadline_seconds: int | None = None

    @model_validator(mode="after")
    def ocr_background_isolated(self):
        if self.ocr_background_enabled and self.env not in {"development", "test"}:
            raise ValueError("Background OCR is an isolated development or test candidate")
        return self

    @model_validator(mode="after")
    def oidc_configuration(self):
        if self.oidc_ca_file and (
            not self.oidc_enabled
            or self.env not in {"development", "test"}
            or not re.fullmatch(r"/[A-Za-z0-9_./-]{1,200}\.(?:pem|crt)", self.oidc_ca_file)
            or ".." in self.oidc_ca_file
        ):
            raise ValueError("An OIDC certificate authority file is a development or test option")
        if not self.oidc_enabled:
            return self
        if self.env not in {"development", "test", "family_alpha"}:
            raise ValueError("OIDC sign-in is not available in this environment")
        parsed = urlsplit(self.oidc_issuer)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or self.oidc_issuer != self.oidc_issuer.strip()
            or len(self.oidc_issuer) > 512
        ):
            raise ValueError("OIDC sign-in requires an exact HTTPS issuer")
        _ = parsed.port
        client_id = self.oidc_client_id
        if not re.fullmatch(r"[\x21-\x7e]{1,128}", client_id):
            raise ValueError("OIDC sign-in requires a client identifier")
        if not self.oidc_client_secret.get_secret_value():
            raise ValueError("OIDC sign-in requires a client secret")
        return self

    @property
    def oidc_redirect_uri(self) -> str:
        origin = self.oidc_redirect_origin or self.external_origin or self.auth_origin
        return origin + "/api/v1/auth/oidc/callback"

    @model_validator(mode="after")
    def external_access(self):
        if not self.external_origin:
            return self
        parsed = urlsplit(self.external_origin)
        if (
            self.external_origin != self.external_origin.lower()
            or parsed.port == 443  # browsers leave the default port out of Origin
            or parsed.hostname == urlsplit(self.auth_origin).hostname
            or "." not in parsed.hostname
        ):
            raise ValueError("The external origin must be the exact address a browser sends")
        if not self.oidc_enabled:
            raise ValueError("External access requires OIDC sign-in")
        if self.oidc_redirect_origin not in {"", self.external_origin}:
            raise ValueError("The OIDC redirect origin must be the external origin")
        return self

    @model_validator(mode="after")
    def calendar_sync_configuration(self):
        # The fetch must be strictly shorter than its own lease (proposal 7.3 item 2).
        if not 1 <= self.calendar_lease_seconds <= 600:
            raise ValueError("The calendar lease must be between 1 and 600 seconds")
        if not 0 < self.calendar_fetch_timeout_seconds < self.calendar_lease_seconds:
            raise ValueError("The calendar fetch timeout must be shorter than the lease")
        return self

    @model_validator(mode="after")
    def local_model_configuration(self):
        for enabled, model, digest in (
            (
                self.document_answers_enabled,
                self.document_answer_model,
                self.document_answer_digest,
            ),
            (self.invoice_drafts_enabled, self.invoice_draft_model, self.invoice_draft_digest),
        ):
            if model and not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_./-]{0,96}:[A-Za-z0-9_.-]{1,30}", model
            ):
                raise ValueError("An explicit local model tag is required")
            if digest and not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ValueError("An exact local model manifest digest is required")
            if enabled and not (model and digest):
                raise ValueError("A local model profile requires explicit model configuration")
        return self

    @field_validator("document_answer_think", mode="before")
    @classmethod
    def strict_answer_think(cls, value):
        return answer_option("think", value)

    @field_validator(
        "document_answer_keep_alive_seconds", "document_answer_deadline_seconds", mode="before"
    )
    @classmethod
    def strict_answer_seconds(cls, value):
        return answer_option("seconds", value)

    @field_validator("document_answer_context_tokens", mode="before")
    @classmethod
    def strict_answer_context(cls, value):
        return answer_option("context", value)

    @model_validator(mode="after")
    def answer_trial_options(self):
        answer_trial(
            self.document_answer_think,
            self.document_answer_keep_alive_seconds,
            self.document_answer_deadline_seconds,
            self.document_answer_context_tokens,
        )
        return self

    @field_validator("invoice_draft_think", mode="before")
    @classmethod
    def strict_think(cls, value):
        # Compose passes an empty string for an unset variable. Only exactly `false` is accepted,
        # as the relay accepts it (not 0, no, off or any other lax boolean).
        return invoice_option("think", value)

    @field_validator(
        "invoice_draft_keep_alive_seconds", "invoice_draft_deadline_seconds", mode="before"
    )
    @classmethod
    def strict_seconds(cls, value):
        # Whole ASCII digits only, as the relay parses them (not 1.0, 1e1, +5 or 1_8).
        return invoice_option("seconds", value)

    @model_validator(mode="after")
    def invoice_trial_options(self):
        invoice_trial(
            self.invoice_draft_think,
            self.invoice_draft_keep_alive_seconds,
            self.invoice_draft_deadline_seconds,
        )
        return self

    @field_validator("postgres_password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if len(password) < 24 or "CHANGE_ME" in password.upper():
            raise ValueError("A generated database password of at least 24 characters is required")
        return value

    @field_validator("ollama_url")
    @classmethod
    def local_runtime_only(cls, value: str) -> str:
        return local_runtime_address(value)

    @field_validator("document_answer_url")
    @classmethod
    def answer_runtime_only(cls, value: str) -> str:
        # Blank means BUTLER_OLLAMA_URL. The exact spec 116 relay address is accepted here and nowhere else.
        if not value:
            return value
        return value if value == ANSWER_RELAY_URL else local_runtime_address(value)

    @field_validator("invoice_draft_url")
    @classmethod
    def invoice_runtime_only(cls, value: str) -> str:
        # The exact spec 082 relay address is accepted here and nowhere else.
        return value if value == INVOICE_RELAY_URL else local_runtime_address(value)

    @field_validator("oidc_redirect_origin", "external_origin")
    @classmethod
    def valid_oidc_redirect_origin(cls, value: str) -> str:
        return value and cls.valid_auth_origin(value)

    @field_validator("auth_origin")
    @classmethod
    def valid_auth_origin(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("An exact HTTPS origin without path or credentials is required")
        # Accessing port also rejects malformed or out-of-range ports.
        _ = parsed.port
        return value

    @property
    def database_url(self) -> str:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
