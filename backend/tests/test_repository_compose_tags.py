"""The repository policy check must read Compose merge tags without hiding what they contain."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "check_repository", ROOT / "scripts/check_repository.py"
)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


def test_merge_tags_keep_their_values_visible_to_the_network_rules():
    loaded = policy.load_compose(
        "services:\n"
        "  api:\n"
        "    networks: !override [invoice_model_host]\n"
        "    ports: !reset []\n"
        "    environment: !override {A: b}\n"
    )
    assert loaded["services"]["api"] == {
        "networks": ["invoice_model_host"],
        "ports": [],
        "environment": {"A": "b"},
    }


def test_every_committed_compose_file_loads():
    paths = sorted((ROOT / "infra/core").glob("*.yml"))
    assert paths
    for path in paths:
        assert isinstance(policy.load_compose(path.read_text()), dict), path.name
