"""The Compose rules of the repository policy check: no tag or extra setting may slip past them."""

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
ANSWERS = (ROOT / "infra/core/answers-local.override.yml").read_text()


def test_the_committed_files_pass():
    assert policy.drafting_errors(yaml.safe_load(DRAFTING)) == []
    assert policy.answers_errors(yaml.safe_load(ANSWERS)) == []
    for path in sorted((ROOT / "infra/core").glob("*.y*ml")):
        assert policy.scan_errors(path.name, policy.load_compose(path.read_text())) == []


@pytest.mark.parametrize(
    "name",
    [
        "compose.yml",
        "invoice-drafts.override.yml",
        "answers-local.override.yml",
        "childcare-model.override.yml",
    ],
)
def test_the_files_with_security_rules_carry_no_tag(name):
    policy.load_rules((ROOT / "infra/core" / name).read_text())


def test_override_is_read_on_a_list_except_in_the_rule_files():
    assert policy.load_compose("a: !override [x]\n") == {"a": ["x"]}
    with pytest.raises(yaml.YAMLError):
        policy.load_rules("a: !override [x]\n")


@pytest.mark.parametrize("load", [policy.load_compose, policy.load_rules])
@pytest.mark.parametrize(
    "text",
    [
        "a: !reset [x]\n",
        "a: !unexpected [x]\n",
        "a: !!str true\n",
        "a: ! true\n",
        "a: !override false\n",
        "a: !override {b: c}\n",
        "!override a: 1\n",
        "!reset a: 1\n",
        "<<: {a: 1}\n",
        "<<: !override [{a: 1}]\n",
        "<<: [!override [x]]\n",
        "<<: !reset {a: 1}\n",
        "<<: [!reset {a: 1}]\n",
        "x: &y !reset {a: 1}\nz:\n  <<: *y\n",
        "a: 1\n---\nb: 2\n",
    ],
)
def test_every_other_tag_or_merge_is_refused(load, text):
    with pytest.raises(yaml.YAMLError):
        load(text)


@pytest.mark.parametrize(
    "service,key,value",
    [
        ("invoice_model_relay", "read_only", False),
        ("invoice_model_relay", "read_only", "true"),
        ("invoice_model_relay", "read_only", 1),
        ("invoice_model_relay", "cap_drop", []),
        ("invoice_model_relay", "cap_add", ["ALL"]),
        ("invoice_model_relay", "privileged", True),
        ("invoice_model_relay", "volumes", ["/:/host"]),
        ("invoice_model_relay", "volumes_from", ["api"]),
        ("invoice_model_relay", "devices", ["/dev/mem"]),
        ("invoice_model_relay", "network_mode", "host"),
        ("invoice_model_relay", "pid", "host"),
        ("invoice_model_relay", "ports", ["11434:11434"]),
        ("invoice_model_relay", "extends", {"service": "api"}),
        ("invoice_model_relay", "security_opt", ["seccomp:unconfined"]),
        ("invoice_model_relay", "command", ["sh"]),
        ("invoice_model_relay", "profiles", []),
        ("invoice_model_relay", "networks", {"default": {}}),
        ("api", "networks", ["invoice_model", "invoice_model_host"]),
        ("api", "ports", ["8000:8000"]),
        ("api", "privileged", True),
        ("web", "ports", ["80:80"]),
        ("web", "build", {"context": "/"}),
        ("invoice_model_relay", "pids_limit", -1),
        ("invoice_model_relay", "mem_limit", "64g"),
        ("invoice_model_relay", "restart", "no"),
        ("invoice_model_relay", "environment", {}),
        ("api", "environment", {"BUTLER_INVOICE_DRAFTS_ENABLED": "true"}),
    ],
)
def test_the_drafting_profile_cannot_gain_a_setting(service, key, value):
    drafting = yaml.safe_load(DRAFTING)
    drafting["services"][service][key] = value
    assert policy.drafting_errors(drafting)


@pytest.mark.parametrize(
    "extra",
    [{"include": ["x.yml"]}, {"volumes": {}}, {"networks": {"invoice_model": {"internal": False}}}],
)
def test_the_drafting_profile_cannot_gain_a_section(extra):
    assert policy.drafting_errors({**yaml.safe_load(DRAFTING), **extra})


@pytest.mark.parametrize(
    "document",
    [
        {"include": ["x.yml"]},
        {"services": {"other": {"extends": {"service": "invoice_model_relay"}}}},
        {"services": {"other": {"networks": ["invoice_model_host"]}}},
        {"services": {"other": {"networks": {"invoice_model_host": {}}}}},
        {"services": {"invoice_model_relay": {"privileged": True}}},
        {"services": {"other": {"networks": ["invoice_model"]}}},
        {"services": {"other": {"network_mode": "host"}}},
        {"services": {"other": {"network_mode": "service:invoice_model_relay"}}},
        {"networks": {"invoice_model": {"internal": False}}},
    ],
)
def test_other_files_cannot_reach_the_relay_or_its_network(document):
    assert policy.scan_errors("other.override.yml", document)


# --- spec 116: the local answers profile is pinned the same way and is a separate sibling --------


@pytest.mark.parametrize(
    "service,key,value",
    [
        ("answer_model_relay", "read_only", False),
        ("answer_model_relay", "read_only", "true"),
        ("answer_model_relay", "cap_drop", []),
        ("answer_model_relay", "cap_add", ["ALL"]),
        ("answer_model_relay", "privileged", True),
        ("answer_model_relay", "volumes", ["/:/host"]),
        ("answer_model_relay", "volumes_from", ["api"]),
        ("answer_model_relay", "devices", ["/dev/mem"]),
        ("answer_model_relay", "network_mode", "host"),
        ("answer_model_relay", "pid", "host"),
        ("answer_model_relay", "ports", ["11434:11434"]),
        ("answer_model_relay", "extends", {"service": "api"}),
        ("answer_model_relay", "security_opt", ["seccomp:unconfined"]),
        ("answer_model_relay", "command", ["sh"]),
        ("answer_model_relay", "profiles", []),
        ("answer_model_relay", "networks", {"default": {}}),
        ("answer_model_relay", "pids_limit", -1),
        ("answer_model_relay", "mem_limit", "64g"),
        ("answer_model_relay", "restart", "no"),
        ("answer_model_relay", "environment", {}),
        ("answer_model_relay", "extra_hosts", ["host.docker.internal:host-gateway", "x:1.2.3.4"]),
        ("api", "networks", ["answer_model", "answer_model_host"]),
        ("api", "networks", ["answer_model", "invoice_model"]),
        ("api", "ports", ["8000:8000"]),
        ("api", "privileged", True),
        ("api", "environment", {"BUTLER_DOCUMENT_ANSWERS_ENABLED": "true"}),
        ("api", "environment", {"BUTLER_DOCUMENT_ANSWER_URL": "http://host.docker.internal:11434"}),
        ("web", "ports", ["80:80"]),
    ],
)
def test_the_answers_profile_cannot_gain_a_setting(service, key, value):
    answers = yaml.safe_load(ANSWERS)
    answers["services"].setdefault(service, {})[key] = value
    assert policy.answers_errors(answers)


@pytest.mark.parametrize(
    "extra",
    [
        {"include": ["x.yml"]},
        {"volumes": {}},
        {"networks": {"answer_model": {"internal": False}}},
        {"networks": {"answer_model": {"internal": True}, "answer_model_host": {"internal": True}}},
    ],
)
def test_the_answers_profile_cannot_gain_a_section(extra):
    assert policy.answers_errors({**yaml.safe_load(ANSWERS), **extra})


def test_each_profile_file_is_pinned_to_its_own_reviewed_profile_only():
    drafting, answers = yaml.safe_load(DRAFTING), yaml.safe_load(ANSWERS)
    assert policy.drafting_errors(answers) and policy.answers_errors(drafting)
    assert set(drafting["networks"]).isdisjoint(answers["networks"])
    assert set(drafting["services"]) & {"invoice_model_relay"} == {"invoice_model_relay"}
    assert set(answers["services"]) & {"invoice_model_relay"} == set()
    # No environment name, alias or profile is shared between the two relays.
    relay_a, relay_i = (
        answers["services"]["answer_model_relay"],
        drafting["services"]["invoice_model_relay"],
    )
    assert set(relay_a["environment"]).isdisjoint(relay_i["environment"])
    assert relay_a["profiles"] != relay_i["profiles"]
    assert (
        relay_a["networks"]["answer_model"]["aliases"]
        != relay_i["networks"]["invoice_model"]["aliases"]
    )


@pytest.mark.parametrize(
    "document",
    [
        {"services": {"other": {"extends": {"service": "answer_model_relay"}}}},
        {"services": {"other": {"networks": ["answer_model_host"]}}},
        {"services": {"other": {"networks": {"answer_model_host": {}}}}},
        {"services": {"other": {"networks": ["answer_model"]}}},
        {"services": {"answer_model_relay": {"privileged": True}}},
        {"services": {"other": {"network_mode": "service:answer_model_relay"}}},
        {"networks": {"answer_model": {"internal": False}}},
        {"networks": {"answer_model_host": {}}},
    ],
)
def test_other_files_cannot_reach_the_answer_relay_or_its_network(document):
    assert policy.scan_errors("other.override.yml", document)


def test_the_synthetic_answers_fixture_and_default_stack_still_pass_unchanged():
    for name in ("compose.yml", "answers-synthetic.override.yml"):
        assert (
            policy.scan_errors(name, policy.load_compose((ROOT / "infra/core" / name).read_text()))
            == []
        )
