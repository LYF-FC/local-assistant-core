#!/bin/bash
# Spec 116 recorded real-stack pass for A5: isolated synthetic Compose project, the answers relay,
# the pinned Qwen4 on the host runtime, one bounded pass of the cases in scripts/answers-local-trial.py.
#   bash scripts/answers-local-trial.sh <expected-head-sha> <absolute-output-directory>
# Synthetic data only; loopback only; its own project, database, ports and subnets (the owner stack,
# the default stack and the spec 113 trial are never touched). It runs one pass and tears the stack down.
# The output directory must be outside this worktree. Needs the Mini's Docker Desktop and the host
# Ollama holding the pinned model; neither exists on the machine where this was written, so this
# script has NOT been run by its author. A pass is a recording, not an acceptance.
#
# Controlled cold-start comparison (spec 116 follow-up). BUTLER_ANSWERS_TRIAL_STEP selects what one run does:
#   ask (default)  the full API pass, unchanged
#   probe          only the first case through the API: wall time, residency, digest of the evidence offered
#   browser        the browser pass, run by the external recorded-browser hook named in BUTLER_ALPHA_BROWSER_HOOK
#                  (arguments: caddy container, CA file, frontend dir, https port, head, recordings directory)
# Every step reads the host runtime (read-only) first and is REFUSED if any model other than the pinned one is
# resident (an exclusive lane), and records the resident models before and after in residency.txt.
#
# Optional overrides (all non-secret): BUTLER_DOCUMENT_ANSWER_MODEL, BUTLER_DOCUMENT_ANSWER_DIGEST,
# BUTLER_DOCUMENT_ANSWER_THINK (default false; empty = unset), BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS
# (default 30; empty = unset), BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS (default unset = cold every call),
# BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS (default unset = 16384; only 16384 or 65536).
set -euo pipefail
umask 077
head_expected="${1:?expected head commit sha}"
out="${2:?absolute output directory outside the worktree}"
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
[[ "$out" = /* && "$out" != "$root"* ]] || { echo "REFUSED: the output directory must be absolute and outside the worktree" >&2; exit 2; }
test "$(git rev-parse HEAD)" = "$head_expected" || { echo "REFUSED: HEAD is not $head_expected" >&2; exit 2; }
test -z "$(git status --porcelain)" || { echo "REFUSED: the worktree is not clean" >&2; exit 2; }
mkdir -p "$out"
model="${BUTLER_DOCUMENT_ANSWER_MODEL:-qwen4:35b-a3b-q4_K_M}"
digest="${BUTLER_DOCUMENT_ANSWER_DIGEST:-5675c05de1b7803300002198bf7410fd1a31bc97d79a3b742dccb2f70bea4bec}"
think="${BUTLER_DOCUMENT_ANSWER_THINK-false}"
deadline="${BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS-30}"
keep_alive="${BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS-}"
context="${BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS-}"
[[ -z "$context" || "$context" = 16384 || "$context" = 65536 ]] || { echo "REFUSED: BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS must be empty, 16384 or 65536" >&2; exit 2; }
step="${BUTLER_ANSWERS_TRIAL_STEP-ask}"
[[ "$step" = ask || "$step" = probe || "$step" = browser ]] || { echo "REFUSED: BUTLER_ANSWERS_TRIAL_STEP must be ask, probe or browser" >&2; exit 2; }
[[ "$step" != browser || -n "${BUTLER_ALPHA_BROWSER_HOOK-}" && -n "${BUTLER_ALPHA_BROWSER_MOVIES-}" ]] || { echo "REFUSED: the browser step needs BUTLER_ALPHA_BROWSER_HOOK and BUTLER_ALPHA_BROWSER_MOVIES" >&2; exit 2; }
# The host must hold exactly this tag with exactly this digest before anything starts (read-only).
python3 -B - "$model" "$digest" <<'PY'
import json, sys, urllib.request
model, digest = sys.argv[1:]
with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as response:
    models = [m for m in json.load(response)["models"] if m.get("name") == model]
assert len(models) == 1 and models[0].get("digest") == digest, "the host does not hold the pinned model"
print("PASS: the host holds the pinned model and digest")
PY
tmp="$(mktemp -d)"
docker_cmd=("$HOME/.docker/bin/docker" --context desktop-linux)
project="local-assistant-core-mvp01-iso-ans116"
database="butler_test_ans116"
http_port=29950
https_port=29954
base=("${docker_cmd[@]}" compose --env-file "$tmp/env" -p "$project" --profile reminders -f infra/core/compose.yml -f infra/core/answers-synthetic.override.yml -f infra/core/mvp01-owner.override.yml -f infra/core/pdf-ingestion.override.yml)
cat > "$tmp/net-core.yml" <<'YAML'
networks:
  edge:
    ipam:
      config:
        - subnet: 172.29.247.112/28
  data:
    ipam:
      config:
        - subnet: 172.29.247.128/28
  ingress:
    ipam:
      config:
        - subnet: 172.29.247.144/28
YAML
cat > "$tmp/net-model.yml" <<'YAML'
networks:
  answer_model:
    ipam:
      config:
        - subnet: 172.29.247.160/28
  answer_model_host:
    ipam:
      config:
        - subnet: 172.29.247.176/28
YAML
isolated=(-f infra/core/mvp01-isolated.override.yml -f "$tmp/net-core.yml")
answers=("${base[@]}" -f infra/core/answers-local.override.yml "${isolated[@]}" -f "$tmp/net-model.yml" --profile answers-local)
cat > "$tmp/env" <<ENV
BUTLER_ENV=test
BUTLER_DOCUMENT_ANSWERS_ENABLED=true
BUTLER_DOCUMENT_ANSWER_MODEL=$model
BUTLER_DOCUMENT_ANSWER_DIGEST=$digest
BUTLER_DOCUMENT_ANSWER_THINK=$think
BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS=$deadline
BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS=$keep_alive
BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS=$context
BUTLER_POSTGRES_DB=$database
BUTLER_POSTGRES_PASSWORD=$(openssl rand -hex 24)
BUTLER_RUNTIME_PASSWORD=$(openssl rand -hex 24)
BUTLER_AUTH_ORIGIN=https://localhost:$https_port
BUTLER_HTTP_PORT=$http_port
BUTLER_HTTPS_PORT=$https_port
BUTLER_ISOLATED_SUBNET=172.29.247.96/28
BUTLER_ISOLATED_IP_RANGE=172.29.247.104/29
BUTLER_ISOLATED_PROXY_IP=172.29.247.98
ENV
cleanup() {
  "${answers[@]}" down --volumes --remove-orphans --timeout 5 > /dev/null 2>&1 || true
  rm -r "$tmp"
}
trap cleanup EXIT
"${docker_cmd[@]}" network ls -q | xargs "${docker_cmd[@]}" network inspect > "$tmp/networks"
"${docker_cmd[@]}" ps -a --format json > "$tmp/containers"
"${docker_cmd[@]}" volume ls --format json > "$tmp/volumes"
"${base[@]}" "${isolated[@]}" config --format json > "$tmp/base.json"
python3 -B scripts/mvp01-isolated-preflight.py --project "$project" --database "$database" --http-port "$http_port" --https-port "$https_port" --config "$tmp/base.json" --networks "$tmp/networks" --containers "$tmp/containers" --volumes "$tmp/volumes"
"${answers[@]}" config --format json > "$tmp/answers.json"
python3 - "$tmp/base.json" "$tmp/answers.json" "$tmp/networks" <<'PY'
import ipaddress, json, sys
from pathlib import Path
base, answers, inventory = (json.loads(Path(p).read_text()) for p in sys.argv[1:])
used = [ipaddress.ip_network(entry["Subnet"]) for n in inventory for entry in (n.get("IPAM", {}).get("Config") or []) if entry.get("Subnet")]
candidate = [ipaddress.ip_network(entry["subnet"]) for n in answers["networks"].values() for entry in n.get("ipam", {}).get("config", [])]
assert len(candidate) == 6 and len(set(candidate)) == 6
for subnet in candidate:
    assert not any(subnet.overlaps(other) for other in used if subnet.version == other.version), f"subnet overlaps Docker inventory: {subnet}"
services, old = answers["services"], base["services"]
relay = services.pop("answer_model_relay")
assert not relay.get("ports") and not relay.get("volumes") and relay["read_only"]
assert set(relay["networks"]) == {"answer_model", "answer_model_host"}
assert answers["networks"]["answer_model"]["internal"]
assert not answers["networks"]["answer_model_host"].get("internal", False)
assert "invoice_model_relay" not in services and "invoice_model" not in answers["networks"]
for name in old:
    if name != "api":
        assert old[name] == services[name], name
assert set(services["api"]["networks"]) == set(old["api"]["networks"]) | {"answer_model"}
assert not services["api"].get("ports")
env = services["api"]["environment"]
assert env["BUTLER_DOCUMENT_ANSWER_URL"] == "http://answer-model-relay:11434"
print("PASS: the reviewed answers relay is the only service with the added host-facing model network")
PY
echo "START: isolated Spec 116 stack, think='$think' deadline='$deadline' keep_alive='$keep_alive' context='$context'"
"${answers[@]}" up -d --wait --wait-timeout 160 --build caddy answer_model_relay
"${answers[@]}" cp caddy:/data/caddy/pki/authorities/local/root.crt "$tmp/ca.crt"
curl --fail --silent --show-error --max-time 10 --cacert "$tmp/ca.crt" "https://localhost:$https_port/api/v1/health" > /dev/null
export BUTLER_MVP01_FIXTURE_MODE=isolated
export BUTLER_MVP01_EXPECTED_DATABASE="$database"
export BUTLER_MVP01_OWNER_PASSWORD="$(openssl rand -hex 24)"
export BUTLER_MVP01_PEER_PASSWORD="$(openssl rand -hex 24)"
"${answers[@]}" run --rm -T -e BUTLER_MVP01_FIXTURE_MODE -e BUTLER_MVP01_EXPECTED_DATABASE -e BUTLER_MVP01_OWNER_PASSWORD -e BUTLER_MVP01_PEER_PASSWORD migrate python - provision < scripts/mvp01-owner-fixtures.py
export BUTLER_DOCUMENT_ANSWER_MODEL="$model"
origin="https://localhost:$https_port"
python3 -B scripts/answers-local-trial.py seed "$origin" "$tmp/ca.crt"
status=0
lane() {
  python3 -B -c 'import json,sys,urllib.request;names=sorted(m["name"] for m in json.load(urllib.request.urlopen("http://127.0.0.1:11434/api/ps",timeout=5))["models"]);print(sys.argv[1],names);sys.exit(0 if all(n==sys.argv[2] for n in names) or sys.argv[1]=="after:" else 1)' "$1" "$model" >> "$out/residency.txt" 2>&1
}
if ! lane "before:"; then
  echo "REFUSED: the host lane is not exclusive or unreadable (see residency.txt)" >&2
  status=1
elif [[ "$step" = probe ]]; then
  python3 -B scripts/answers-local-trial.py probe "$origin" "$tmp/ca.crt" "$out/probe.jsonl" || status=$?
elif [[ "$step" = browser ]]; then
  caddy=$("${answers[@]}" ps -q caddy)
  test -n "$caddy"
  /bin/bash "$BUTLER_ALPHA_BROWSER_HOOK" "$caddy" "$tmp/ca.crt" "$root/frontend" "$https_port" "$head_expected" "$BUTLER_ALPHA_BROWSER_MOVIES" || status=$?
else
  python3 -B scripts/answers-local-trial.py ask "$origin" "$tmp/ca.crt" "$out/report.jsonl" || status=$?
fi
lane "after:" || true
"${answers[@]}" logs --no-color --no-log-prefix --timestamps answer_model_relay > "$out/relay.log" 2>&1 || true
python3 -B scripts/answers-local-trial.py clean "$origin" "$tmp/ca.crt" || true
printf 'head=%s model=%s digest=%s think=%s deadline=%s keep_alive=%s context=%s step=%s exit=%s\n' "$head_expected" "$model" "$digest" "$think" "$deadline" "$keep_alive" "$context" "$step" "$status" > "$out/run.txt"
echo "DONE: exit $status; recorded in $out (report.jsonl or probe.jsonl, residency.txt, relay.log, run.txt)"
exit "$status"
