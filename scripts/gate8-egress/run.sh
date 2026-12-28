#!/usr/bin/env bash
# Gate 8 case G8-A: network loss against the real disposable app stack.
# Synthetic data only. Builds ONE disposable Compose project, adds ONE disposable --internal Docker network that holds a
# synthetic "external" sentinel container, connects exactly one service container (api) to it, then cuts and restores that
# one attachment with `docker network disconnect` / `connect` while a real browser uses the app. Tears down only what this
# run created. Writes nothing into the repository.
#
#   bash scripts/gate8-egress/run.sh [--expect-head <sha>]
#
# Needs Docker Desktop or Docker Engine, Docker Compose >= 2.24, python3, openssl, curl. macOS: the browser container
# reaches the stack's loopback port through host.docker.internal. Not a hosted-CI step: see specs/tooling-004-*/spec.md.
#
# NEVER cut: PostgreSQL, the host network or VPN. Shared Ollama is not part of this project and is never touched. Every
# docker connect / disconnect / remove goes through a wrapper that reads labels first and refuses on a mismatch.
#
# Exit 0 only if: preflight passed; the sentinel is unreachable from api before it is connected; reachable (by address and by
# name) after connect; unreachable once cut; the browser case passed with 0 skipped / 0 flaky and has a video and a trace;
# the sentinel is reachable again after reconnect; exactly one task and one reminder exist for this run; and teardown left
# nothing that carries this run's labels or project.
#
# This case does NOT show: queued external work, pending or unavailable states for an external destination, or exactly-once
# delivery after reconnect. The app has no outbound integration besides the local model relay; that depends on Gates 5 and 7.
# Compatible with macOS bash 3.2.
set -euo pipefail
umask 077
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
PROJECT=local-assistant-core-g8-egress
DATABASE=butler_g8
HTTP_PORT=29805
HTTPS_PORT=29808
ORIGIN="https://localhost:$HTTPS_PORT"
EXT_NET="$PROJECT-external"
EXT_SUBNET=172.29.250.64/28
SENTINEL="$PROJECT-sentinel"
SENTINEL_IP=172.29.250.66
SENTINEL_ALIAS=gate8-sentinel
SENTINEL_PORT=8099
BROWSER="$PROJECT-browser"
RUN_ID="g8-$(date -u +%Y%m%d%H%M%S)-$$"
LABEL_RUN=butler.gate8.run
EXPECT_HEAD=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --expect-head) EXPECT_HEAD="${2:-}"; shift 2 ;;
    *) echo "usage: $0 [--expect-head <sha>]" >&2; exit 64 ;;
  esac
done
say() { printf '[gate8-egress] %s\n' "$*"; }
die() { printf '\n[gate8-egress] REFUSED: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- preflight (nothing is started or changed)
for tool in docker git python3 openssl curl shasum; do command -v "$tool" >/dev/null 2>&1 || die "$tool is not installed"; done
docker info >/dev/null 2>&1 || die "the Docker engine is not running"
python3 -I - "$(docker compose version --short 2>/dev/null || echo 0)" <<'PY' || die "Docker Compose >= 2.24 is required (the isolated override uses !override)"
import sys
v = tuple(int(x) for x in sys.argv[1].lstrip("v").split("-")[0].split(".")[:2] or [0])
sys.exit(0 if v >= (2, 24) else 1)
PY
HEAD_SHA="$(git -C "$REPO" rev-parse HEAD)"
[ -z "$EXPECT_HEAD" ] || [ "$HEAD_SHA" = "$EXPECT_HEAD" ] || [ "$(git -C "$REPO" rev-parse --short "$EXPECT_HEAD" 2>/dev/null || true)" = "$(git -C "$REPO" rev-parse --short HEAD)" ] || die "checkout is at $HEAD_SHA, not $EXPECT_HEAD"
[ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || die "tracked files in the checkout are modified"

# One private recording run folder (default ~/Movies/Butler Playwright/local/<sha>/...): videos, traces, report, logs.
# shellcheck source=scripts/recording-env.sh
BUTLER_RECORDING_LANE=gate8-egress BUTLER_RECORDING_SPEC=tooling-004 BUTLER_RECORDING_GATE=8 . "$REPO/scripts/recording-env.sh"
RUN="$BUTLER_RECORDING_RUN_DIR"; EVIDENCE="$RUN/evidence-g8"
mkdir -p -m 700 "$EVIDENCE" "$RUN/logs"
STATE="$(mktemp -d "${TMPDIR:-/tmp}/g8-state.XXXXXX")"   # env file with throwaway passwords, public CA, handshake; outside the repository, removed at the end
HS="$STATE/handshake"; mkdir -m 700 "$HS"
ACTIONS="$RUN/gate8-actions.log"; : > "$ACTIONS"
say "run $RUN_ID; run folder (recordings, report, logs): $RUN"
RECORDING_ARGS=()
while IFS= read -r line; do RECORDING_ARGS+=("$line"); done < <(python3 "$REPO/scripts/recording.py" docker-args)
# Shell variables override the env file: clear every inherited one.
for v in $(env | sed -n 's/^\(BUTLER_[A-Z0-9_]*\)=.*/\1/p' | sed '/^BUTLER_RECORDING/d;/^BUTLER_RECORDINGS_DIR$/d'); do unset "$v"; done
unset COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES

rand() { openssl rand -hex 32; }
OWNER_PASSWORD="$(rand)"
{
  echo "BUTLER_ENV=development"
  echo "BUTLER_POSTGRES_DB=$DATABASE"
  echo "BUTLER_POSTGRES_USER=butler"
  echo "BUTLER_POSTGRES_PASSWORD=$(rand)"
  echo "BUTLER_RUNTIME_PASSWORD=$(rand)"
  echo "BUTLER_HTTP_PORT=$HTTP_PORT"
  echo "BUTLER_HTTPS_PORT=$HTTPS_PORT"
  echo "BUTLER_AUTH_ORIGIN=$ORIGIN"
  echo "BUTLER_SPEECH_ENABLED=false"
  echo "BUTLER_ISOLATED_SUBNET=172.29.250.0/28"
  echo "BUTLER_ISOLATED_IP_RANGE=172.29.250.8/29"
  echo "BUTLER_ISOLATED_PROXY_IP=172.29.250.2"
} > "$STATE/pilot.env"
chmod 600 "$STATE/pilot.env"

pilot() {
  docker compose --env-file "$STATE/pilot.env" -p "$PROJECT" \
    -f "$REPO/infra/core/compose.yml" -f "$REPO/infra/core/mvp01-isolated.override.yml" \
    -f "$HERE/network.override.yml" "$@"
}

{ docker network inspect $(docker network ls -q) > "$STATE/networks.json" &&
  docker ps -a --format json > "$STATE/containers.json" &&
  docker volume ls --format json > "$STATE/volumes.json" &&
  python3 -I "$HERE/check_stack.py" inventory "$PROJECT" "$HTTP_PORT" "$HTTPS_PORT" "$EXT_NET" "$STATE/networks.json" "$STATE/containers.json" "$STATE/volumes.json"
} || die "pinned networks, ports, project name or the extra network name are not free; nothing was started"
rm -f "$STATE/networks.json" "$STATE/containers.json" "$STATE/volumes.json"
pilot --profile '*' config --format json | python3 -I "$HERE/check_stack.py" config "$HTTP_PORT" "$HTTPS_PORT" || die "rendered Compose configuration was refused; nothing was started"
say "preflight passed (head $HEAD_SHA, subnets 172.29.250.0/26 + $EXT_SUBNET, loopback ports $HTTP_PORT/$HTTPS_PORT)"
say "SCOPE: this case does NOT show queued external work, pending or unavailable states for an external destination, or exactly-once delivery after reconnect (the app has no outbound integration besides the local model relay; that depends on Gates 5 and 7)"

# ---------------------------------------------------------------- label-checked Docker mutations (the only ones in this script)
API_ID="" SENTINEL_ID="" ATTACHED=0 NET_MADE=0 SENT_MADE=0
log_action() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >> "$ACTIONS"; }
clabel() { docker inspect --type container --format "{{ index .Config.Labels \"$2\" }}" "$1"; }
guard_net() {   # the network is this run's, and internal (no route off the host)
  [ "$(docker network inspect --format "{{ index .Labels \"$LABEL_RUN\" }}" "$EXT_NET")" = "$RUN_ID" ] || die "network $EXT_NET does not carry this run's label; refusing to touch it"
  [ "$(docker network inspect --format '{{.Internal}}' "$EXT_NET")" = true ] || die "network $EXT_NET is not --internal; refusing to use it"
}
guard_api() {   # the container is the api service of THIS Compose project, nothing else (never postgres, caddy, a host or foreign container)
  [ -n "$API_ID" ] || die "no api container id"
  [ "$(clabel "$API_ID" com.docker.compose.project)" = "$PROJECT" ] || die "container $API_ID is not of project $PROJECT"
  [ "$(clabel "$API_ID" com.docker.compose.service)" = api ] || die "container $API_ID is not the api service"
}
guard_sentinel() { [ "$(clabel "$SENTINEL" "$LABEL_RUN")" = "$RUN_ID" ] || die "container $SENTINEL does not carry this run's label; refusing to touch it"; }
g8_connect() { guard_net; guard_api; log_action "docker network connect $EXT_NET $API_ID (api)"; docker network connect "$EXT_NET" "$API_ID"; ATTACHED=1; }
g8_disconnect() { guard_net; guard_api; log_action "docker network disconnect $EXT_NET $API_ID (api)"; docker network disconnect "$EXT_NET" "$API_ID"; ATTACHED=0; }
g8_rm_sentinel() { guard_sentinel; log_action "docker rm -f $SENTINEL"; docker rm -f "$SENTINEL" >/dev/null; SENT_MADE=0; }
g8_rm_network() { guard_net; log_action "docker network rm $EXT_NET"; docker network rm "$EXT_NET" >/dev/null; NET_MADE=0; }

# ---------------------------------------------------------------- teardown, always: removes only what this run created
STARTED=0 BROWSER_PID="" FAIL=0
teardown() {
  status=$?
  set +e
  if [ -n "$BROWSER_PID" ]; then kill "$BROWSER_PID" 2>/dev/null; fi
  docker inspect --type container "$BROWSER" >/dev/null 2>&1 && [ "$(clabel "$BROWSER" "$LABEL_RUN")" = "$RUN_ID" ] && docker rm -f "$BROWSER" >/dev/null 2>&1
  if [ "$STARTED" = 1 ]; then
    for svc in api caddy postgres; do pilot logs --no-color --tail 300 "$svc" > "$RUN/logs/$svc.log" 2>&1; done
  fi
  if [ "$NET_MADE" = 1 ]; then
    # Subshells: a refused label check (die) must not stop the remaining, independent cleanup steps.
    if [ "$ATTACHED" = 1 ] && [ -n "$API_ID" ]; then ( g8_disconnect ) >> "$RUN/logs/teardown.log" 2>&1; fi
    if [ "$SENT_MADE" = 1 ]; then ( g8_rm_sentinel ) >> "$RUN/logs/teardown.log" 2>&1; fi
    ( g8_rm_network ) >> "$RUN/logs/teardown.log" 2>&1
  elif [ "$SENT_MADE" = 1 ]; then
    ( g8_rm_sentinel ) >> "$RUN/logs/teardown.log" 2>&1
  fi
  if [ "$STARTED" = 1 ]; then pilot down --volumes --remove-orphans > "$RUN/logs/down.log" 2>&1; fi
  # Nothing of this run may be left: no container, network or volume with its run label or project.
  left="$(docker ps -a -q --filter "label=$LABEL_RUN=$RUN_ID"; docker ps -a -q --filter "label=com.docker.compose.project=$PROJECT"; \
          docker network ls -q --filter "label=$LABEL_RUN=$RUN_ID"; docker network ls -q --filter "label=com.docker.compose.project=$PROJECT"; \
          docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT")"
  if [ -n "$left" ]; then say "FAIL teardown left objects of this run behind: $(echo "$left" | tr '\n' ' ')"; status=1
  else say "teardown removed everything this run created (containers, the internal network, the sentinel, project volumes) and nothing else; verified by label"; fi
  rm -rf "$STATE"
  butler_recording_index
  exit "$status"
}
trap teardown EXIT

# ---------------------------------------------------------------- build and start the stack (PostgreSQL stays attached to its data network throughout)
STARTED=1
pilot build > "$RUN/logs/build.log" 2>&1 || { tail -n 40 "$RUN/logs/build.log" >&2; die "build failed"; }
pilot up -d --wait --wait-timeout 300 api web caddy > "$RUN/logs/up.log" 2>&1 || { tail -n 40 "$RUN/logs/up.log" >&2; die "stack did not become healthy"; }
VERSION="$(pilot exec -T postgres psql -U butler -d "$DATABASE" -Atc 'SELECT version_num FROM alembic_version')"
[ -n "$VERSION" ] || die "no migration revision found"
ROLE="$(pilot exec -T postgres psql -U butler -d "$DATABASE" -Atc "SELECT rolname || ':super=' || rolsuper::text || ':bypassrls=' || rolbypassrls::text FROM pg_roles WHERE rolname='butler_runtime'")"
[ "$ROLE" = "butler_runtime:super=false:bypassrls=false" ] || die "runtime role is '$ROLE'"
say "disposable database at migration $VERSION; runtime role $ROLE"
G8_OWNER_PASSWORD="$OWNER_PASSWORD" pilot run --rm -T -e G8_OWNER_PASSWORD migrate python - < "$HERE/seed.py" > "$RUN/logs/seed.log" 2>&1 || { cat "$RUN/logs/seed.log" >&2; die "provisioning failed"; }
say "synthetic owner created"

# ---------------------------------------------------------------- trust only this run's public development CA
for _ in $(seq 1 30); do
  pilot cp caddy:/data/caddy/pki/authorities/local/root.crt "$STATE/root.crt" >/dev/null 2>&1 && break
  curl -sk "$ORIGIN/api/v1/live" >/dev/null 2>&1 || true   # the first TLS handshake makes Caddy issue its certificates
  sleep 2
done
[ -s "$STATE/root.crt" ] || die "could not export the public development CA"
curl --fail --silent --cacert "$STATE/root.crt" "$ORIGIN/api/v1/health" >/dev/null || die "health over verified TLS failed"
! curl --fail --silent "$ORIGIN/api/v1/health" >/dev/null 2>&1 || die "the CA is unexpectedly trusted system-wide"
spki() { openssl pkey -pubin -outform der | openssl dgst -sha256 -binary | openssl base64; }
SPKI_LIST="$(openssl x509 -in "$STATE/root.crt" -pubkey -noout | spki)"
LEAF="$(openssl s_client -connect "127.0.0.1:$HTTPS_PORT" -servername localhost </dev/null 2>/dev/null | openssl x509 -pubkey -noout 2>/dev/null | spki || true)"
[ -z "$LEAF" ] || SPKI_LIST="$SPKI_LIST,$LEAF"

# ---------------------------------------------------------------- the synthetic "external" network, sentinel, and the probe
API_ID="$(pilot ps -q api)"; guard_api
API_IMAGE="$(docker inspect --type container --format '{{.Image}}' "$API_ID")"
docker network create --internal --subnet "$EXT_SUBNET" --label "$LABEL_RUN=$RUN_ID" "$EXT_NET" > /dev/null
NET_MADE=1; log_action "docker network create --internal $EXT_NET $EXT_SUBNET"; guard_net
SENTINEL_CODE='import http.server
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = b"gate8-sentinel-ok"
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
http.server.HTTPServer(("0.0.0.0", '"$SENTINEL_PORT"'), H).serve_forever()'
docker run -d --name "$SENTINEL" --network "$EXT_NET" --ip "$SENTINEL_IP" --network-alias "$SENTINEL_ALIAS" \
  --label "$LABEL_RUN=$RUN_ID" --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 32 --memory 128m \
  --entrypoint python "$API_IMAGE" -c "$SENTINEL_CODE" > /dev/null
SENT_MADE=1; log_action "docker run $SENTINEL on $EXT_NET (the already-built api image; python only)"; guard_sentinel
SENTINEL_ID="$(docker inspect --type container --format '{{.Id}}' "$SENTINEL")"
URL_IP="http://$SENTINEL_IP:$SENTINEL_PORT/"; URL_NAME="http://$SENTINEL_ALIAS:$SENTINEL_PORT/"
PROBE_CODE='import sys, urllib.request
try:
    body = urllib.request.urlopen(sys.argv[1], timeout=3).read().decode()
except Exception as error:
    print("unreachable:" + type(error).__name__); sys.exit(1)
print("reachable:" + body); sys.exit(0 if body == "gate8-sentinel-ok" else 2)'
probe_from() { docker exec "$1" python -c "$PROBE_CODE" "$2" 2>&1; }
# expect <api|sentinel> <reachable|unreachable> <url> <label> [tries]
expect() {
  local who="$1" want="$2" url="$3" label="$4" tries="${5:-1}" out="" n=0 target="$API_ID"
  [ "$who" = sentinel ] && target="$SENTINEL_ID"
  while [ "$n" -lt "$tries" ]; do
    n=$((n + 1)); out="$(probe_from "$target" "$url" || true)"
    case "$out" in "$want"*) say "  $label: $out  (as expected: $want)"; echo "$label: $out" >> "$RUN/probes.txt"; return 0 ;; esac
    [ "$n" -lt "$tries" ] && sleep 1
  done
  echo "$label: $out (WANTED $want)" >> "$RUN/probes.txt"
  die "$label: got '$out', wanted $want"
}
words() { tr ' ' '\n' | sed '/^$/d' | LC_ALL=C sort | tr '\n' ' '; }
api_nets() { docker inspect --type container --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$API_ID" | words; }
ext_members() { docker network inspect --format '{{range $id, $c := .Containers}}{{$id}} {{end}}' "$EXT_NET" | words; }
: > "$RUN/probes.txt"

say "baseline: api is not attached to the external network yet"
[ "$(api_nets)" = "${PROJECT}_app ${PROJECT}_data " ] || die "api networks are '$(api_nets)' before the connect"
expect api unreachable "$URL_IP" "baseline: api -> sentinel by address, not attached"
expect sentinel reachable "http://127.0.0.1:$SENTINEL_PORT/" "baseline: the sentinel serves on its own loopback"
say "control: connect ONLY api to the external network"
g8_connect
[ "$(api_nets)" = "${EXT_NET} ${PROJECT}_app ${PROJECT}_data " ] || die "api networks are '$(api_nets)' after the connect"
[ "$(ext_members)" = "$(printf '%s %s ' "$API_ID" "$SENTINEL_ID" | words)" ] || die "the external network holds more than api and the sentinel: $(ext_members)"
expect api reachable "$URL_IP" "control: api -> sentinel by address" 10
expect api reachable "$URL_NAME" "control: api -> sentinel by name" 10

# ---------------------------------------------------------------- the browser case runs while this script cuts and restores
IMAGE="butler-gate8-egress-browser:$(shasum -a 256 "$REPO/frontend/package-lock.json" | cut -c1-12)"
say "building the Node 26 browser image $IMAGE (locked Playwright; cached after the first build)"
docker build -q -t "$IMAGE" -f "$REPO/scripts/family-alpha-browser/Dockerfile" "$REPO/frontend" > "$RUN/logs/browser-image.log" 2>&1 || { tail -n 40 "$RUN/logs/browser-image.log" >&2; die "browser image build failed"; }
[ "$(docker run --rm "$IMAGE" node -p 'process.versions.node.split(".")[0]')" = 26 ] || die "browser image is not Node 26"
say "starting the browser case (video and trace are always on)"
G8_OWNER_PASSWORD="$OWNER_PASSWORD" docker run --rm --name "$BROWSER" --label "$LABEL_RUN=$RUN_ID" --shm-size 1g --cap-drop ALL --cap-add DAC_OVERRIDE --security-opt no-new-privileges \
  --add-host host.docker.internal:host-gateway \
  "${RECORDING_ARGS[@]}" \
  -v "$REPO/frontend/gate8-egress:/work/frontend/gate8-egress:ro" \
  -v "$REPO/frontend/recording.config.ts:/work/frontend/recording.config.ts:ro" \
  -v "$STATE/root.crt:/case/root.crt:ro" -v "$HS:/handshake" \
  -e BUTLER_BROWSER_TESTS=1 -e "BUTLER_E2E_ORIGIN=$ORIGIN" -e NODE_EXTRA_CA_CERTS=/case/root.crt \
  -e G8_RUN=/recordings/evidence-g8 -e "G8_RUN_ID=$RUN_ID" -e G8_HANDSHAKE=/handshake -e "G8_SPKI_LIST=$SPKI_LIST" -e G8_HOST_ALIAS=host.docker.internal \
  -e G8_OWNER_PASSWORD \
  "$IMAGE" npx --no-install playwright test --config gate8-egress/playwright.config.ts > "$RUN/logs/playwright.log" 2>&1 &
BROWSER_PID=$!

abort() { printf '%s' "$1" > "$HS/abort"; die "$1"; }
wait_marker() {   # <name> <seconds>: the browser must still be running, and must not have asked to stop
  local name="$1" left="$2"
  while [ ! -f "$HS/$name" ]; do
    [ ! -f "$HS/abort-from-test" ] || { tail -n 30 "$RUN/logs/playwright.log" >&2; die "the browser case failed while waiting for $name: $(head -c 600 "$HS/abort-from-test")"; }
    kill -0 "$BROWSER_PID" 2>/dev/null || { tail -n 30 "$RUN/logs/playwright.log" >&2; die "the browser case ended before $name"; }
    left=$((left - 1)); [ "$left" -gt 0 ] || abort "timed out waiting for the browser marker $name"
    sleep 1
  done
}
wait_marker ready 240
say "browser is signed in and on Tasks"
expect api reachable "$URL_IP" "pre-cut control: api -> sentinel by address"
say "CUT: docker network disconnect (api only)"
g8_disconnect
case "$(api_nets)" in *"$EXT_NET"*) abort "api is still attached to the external network after the disconnect" ;; esac
[ "$(ext_members)" = "$SENTINEL_ID " ] || abort "the external network holds '$(ext_members)' after the cut, wanted the sentinel only"
expect sentinel reachable "http://127.0.0.1:$SENTINEL_PORT/" "cut: the sentinel is still up (so a failure below is the cut, not a dead sentinel)"
expect api unreachable "$URL_IP" "cut: api -> sentinel by address"
expect api unreachable "$URL_NAME" "cut: api -> sentinel by name"
curl --fail --silent --cacert "$STATE/root.crt" "$ORIGIN/api/v1/health" >/dev/null || abort "the app itself is not healthy during the cut"
: > "$HS/cut-ok"
say "cut verified; the browser now does the parent journey (create + read a task and a reminder, reload) while api is cut"
wait_marker journey-done 240
expect api unreachable "$URL_IP" "still cut after the journey: api -> sentinel by address"
say "RECONNECT: docker network connect (api only)"
g8_connect
expect api reachable "$URL_IP" "reconnect: api -> sentinel by address" 15
expect api reachable "$URL_NAME" "reconnect: api -> sentinel by name" 15
: > "$HS/reconnected"
wait_marker finished 240
PLAYWRIGHT=0; wait "$BROWSER_PID" || PLAYWRIGHT=$?
BROWSER_PID=""
cat "$RUN/logs/playwright.log"

# ---------------------------------------------------------------- independent checks outside the browser container
if [ "$PLAYWRIGHT" != 0 ]; then say "FAIL playwright exited $PLAYWRIGHT"; FAIL=1; fi
python3 -I "$HERE/verify_report.py" "$EVIDENCE/report.json" "$RUN" || FAIL=1
sql() { pilot exec -T postgres psql -U butler -d "$DATABASE" -Atc "$1"; }
TITLE="Gate 8 cut-time task $RUN_ID"
TASKS_WITH_TITLE="$(sql "SELECT count(*) FROM manual_tasks WHERE title='$TITLE' AND state='active'")"
TASKS_TOTAL="$(sql "SELECT count(*) FROM manual_tasks")"
REMINDERS_FOR_TASK="$(sql "SELECT count(*) FROM task_reminders r JOIN manual_tasks t ON t.id=r.task_id WHERE t.title='$TITLE'")"
REMINDERS_TOTAL="$(sql "SELECT count(*) FROM task_reminders")"
printf 'tasks with the run title: %s (total %s); reminders for it: %s (total %s)\n' "$TASKS_WITH_TITLE" "$TASKS_TOTAL" "$REMINDERS_FOR_TASK" "$REMINDERS_TOTAL" | tee "$RUN/db-counts.txt"
[ "$TASKS_WITH_TITLE" = 1 ] && [ "$TASKS_TOTAL" = 1 ] || { say "FAIL expected exactly one task made during the cut"; FAIL=1; }
[ "$REMINDERS_FOR_TASK" = 1 ] && [ "$REMINDERS_TOTAL" = 1 ] || { say "FAIL expected exactly one reminder made during the cut"; FAIL=1; }
[ -s "$ACTIONS" ] && say "every Docker mutation of the run is in $ACTIONS (network connect/disconnect only ever named the api container)"
if [ "$FAIL" = 0 ]; then say "PASS Gate 8 G8-A network-loss case at $HEAD_SHA"; else say "FAILED; evidence is in $RUN"; fi
say "NOT SHOWN by this case: queued external work; pending or unavailable states for an external destination; exactly-once delivery after reconnect (depends on Gates 5 and 7)"
say "evidence: $RUN (evidence-g8/report.json and evidence.json, probes.txt, db-counts.txt, gate8-actions.log, logs/, video and trace)"
exit "$FAIL"
