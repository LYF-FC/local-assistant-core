"""Spec 127: the settings check accepts one good file and names each bad setting without printing its value."""

import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("external_access_config", HERE / "external-access-config.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

GOOD = {
    "BUTLER_EXTERNAL_HOST": "butler.example.test",
    "BUTLER_PROXY_SECRET": "ab" * 32,
    "BUTLER_LAN_ADDRESS": "192.168.1.10",
    "BUTLER_OIDC_ENABLED": "true",
    "BUTLER_OIDC_ISSUER": "https://sso.example.test/webman/sso",
    "BUTLER_PROVIDER_HOST": "sso.example.test",
    "BUTLER_PROVIDER_ADDRESS": "192.168.1.20:443",
    "BUTLER_OIDC_CLIENT_ID": "synthetic",
    "BUTLER_OIDC_CLIENT_SECRET": "synthetic",
}
BAD = [
    ("BUTLER_EXTERNAL_HOST", "https://butler.example.test"),
    ("BUTLER_EXTERNAL_HOST", "Butler.example.test"),
    ("BUTLER_EXTERNAL_HOST", "localhost"),
    ("BUTLER_PROXY_SECRET", "short"),
    ("BUTLER_PROXY_SECRET", "*" * 64),
    ("BUTLER_LAN_ADDRESS", "0.0.0.0"),
    ("BUTLER_LAN_ADDRESS", "127.0.0.1"),
    ("BUTLER_LAN_ADDRESS", "8.8.8.8"),
    ("BUTLER_OIDC_ENABLED", "false"),
    ("BUTLER_PROVIDER_HOST", "other.example.test"),
    ("BUTLER_PROVIDER_ADDRESS", "192.168.1.20"),
    ("BUTLER_PROVIDER_ADDRESS", "192.168.1.20:99999"),
    ("BUTLER_OIDC_CLIENT_SECRET", ""),
    ("BUTLER_OIDC_REDIRECT_ORIGIN", "https://localhost:8443"),
]

assert module.problems(module.read("\n".join(f"{k}={v}" for k, v in GOOD.items()) + "\n# X=1\n")) == []
for name, value in BAD:
    found = module.problems({**GOOD, name: value})
    assert len(found) == 1 and found[0].startswith(name + ":"), (name, value, found)
    assert len(value) < 6 or value not in found[0]
print(f"External access settings check: {len(BAD)} bad settings refused")
