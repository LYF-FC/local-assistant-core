"""The repository policy check must read Compose merge tags without letting them hide a change."""

import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "check_repository", ROOT / "scripts/check_repository.py"
)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)
DRAFTING = (ROOT / "infra/core/invoice-drafts.override.yml").read_text()


def test_override_keeps_normal_types_and_reset_removes_the_value():
    loaded = policy.load_compose(
        "a: !override [x]\n"
        "b: !override {c: d}\n"
        "e: !override false\n"
        "f: !override 'false'\n"
        "g: !reset [ALL]\n"
    )
    assert loaded == {"a": ["x"], "b": {"c": "d"}, "e": False, "f": "false", "g": None}


def test_unknown_tags_are_refused():
    with pytest.raises(yaml.YAMLError):
        policy.load_compose("a: !unexpected [x]\n")


def test_every_committed_compose_file_loads():
    paths = sorted((ROOT / "infra/core").glob("*.yml"))
    assert paths
    for path in paths:
        assert isinstance(policy.load_compose(path.read_text()), dict), path.name


def test_the_committed_drafting_profile_passes():
    assert policy.drafting_errors(policy.load_compose(DRAFTING)) == []


@pytest.mark.parametrize(
    "key,value",
    [
        ("read_only", "!override false"),
        ("read_only", "!override 'false'"),
        ("read_only", "!reset true"),
        ("cap_drop", "!reset [ALL]"),
        ("cap_drop", "!override []"),
        ("profiles", "!reset [invoice-drafts]"),
        ("networks", "!reset []"),
        ("volumes", "!override ['/:/host']"),
        ("ports", "!override ['11434:11434']"),
        ("network_mode", "!override host"),
    ],
)
def test_a_tag_cannot_weaken_the_relay(key, value):
    drafting = policy.load_compose(DRAFTING)
    relay = drafting["services"]["invoice_model_relay"]
    relay[key] = policy.load_compose(f"v: {value}\n")["v"]
    assert policy.drafting_errors(drafting)
