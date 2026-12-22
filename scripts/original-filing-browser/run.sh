#!/usr/bin/env bash
# Spec 119 disposable browser case: the actual "File original" action for a copy-restricted PDF on a dedicated family
# installation (BUTLER_ENV=family_alpha). Synthetic data only. Builds ONE disposable Compose project, generates a synthetic
# copy-restricted PDF outside the repository, runs the real-browser case inside a Node 26 browser container, stops and
# starts the whole stack (database included), runs a second recorded browser case against the restarted stack, checks the
# filed copy and the database on the host independently, and tears the project down again. Writes nothing into the
# repository; the destination directory is never deleted (it keeps the filed copy as evidence).
#
#   bash scripts/original-filing-browser/run.sh --destination <empty dir> [--expect-head <sha>]
#
# The destination is a disposable, empty, unsynced directory outside the repository that this script bind-mounts into the
# folder worker only. No path, hash or size is built into this repository: the fixture is generated, measured and compared.
# It reuses the Spec 117 harness pieces (Dockerfile, pinned networks, check_stack.py, same reserved subnet block), so it
# cannot run at the same time as scripts/family-alpha-browser/run.sh; the inventory step refuses if that stack is up.
#
# Needs Docker Desktop (macOS: the browser container reaches the stack's loopback port through host.docker.internal),
# Docker Compose >= 2.24, python3, openssl, shasum, cmp and curl. Not a hosted-CI step: hosted CI cannot mount a marked,
# activated family folder here; see specs/119-opaque-original-filing/convergence.md.
# Exit 0 only if: preflight passed, BOTH browser cases passed with 0 skipped / 0 flaky and a video and a trace each, the whole
# stack was really restarted, the host sees exactly one filed copy equal to the fixture (same inode before and after the
# restart), the one durable filing row is `filed`, and the audit shows the family_alpha environment and the refusals.
# Compatible with macOS bash 3.2.
set -euo pipefail
umask 077
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO="$(cd "$HERE/../.." && pwd -P)"
SHARED="$REPO/scripts/family-alpha-browser"   # Dockerfile, network.override.yml, check_stack.py
PROJECT=local-assistant-core-s119-original
DATABASE=butler_family_s119
HTTP_PORT=29795
HTTPS_PORT=29798
ORIGIN="https://localhost:$HTTPS_PORT"
DEST="" EXPECT_HEAD=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --destination) DEST="${2:-}"; shift 2 ;;
    --expect-head) EXPECT_HEAD="${2:-}"; shift 2 ;;
    *) echo "usage: $0 --destination <empty dir> [--expect-head <sha>]" >&2; exit 64 ;;
  esac
done
say() { printf '[original-119] %s\n' "$*"; }
die() { printf '\n[original-119] REFUSED: %s\n' "$*" >&2; exit 1; }
[ -n "$DEST" ] || die "--destination is required"
[ -d "$DEST" ] && [ ! -L "$DEST" ] || die "destination must be an existing directory (not a symlink)"
DEST="$(cd "$DEST" && pwd -P)"

# ---------------------------------------------------------------- preflight (nothing is started or changed)
for tool in docker git python3 openssl shasum cmp curl; do command -v "$tool" >/dev/null 2>&1 || die "$tool is not installed"; done
docker info >/dev/null 2>&1 || die "the Docker engine is not running"
python3 -I - "$(docker compose version --short 2>/dev/null || echo 0)" <<'PY' || die "Docker Compose >= 2.24 is required (the isolated override uses !override)"
import sys
v = tuple(int(x) for x in sys.argv[1].lstrip("v").split("-")[0].split(".")[:2] or [0])
sys.exit(0 if v >= (2, 24) else 1)
PY
HEAD_SHA="$(git -C "$REPO" rev-parse HEAD)"
[ -z "$EXPECT_HEAD" ] || [ "$HEAD_SHA" = "$EXPECT_HEAD" ] || die "checkout is at $HEAD_SHA, not $EXPECT_HEAD"
[ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || die "tracked files in the checkout are modified"
[ -z "$(ls -A "$DEST")" ] || die "destination is not empty (the init step only accepts an empty directory; use a fresh one)"
case "$DEST" in "$HOME/Library/Mobile Documents"*|"$HOME/Dropbox"*|"$HOME/Library/CloudStorage"*) die "destination looks cloud-synced" ;; esac
case "$DEST" in "$REPO"|"$REPO"/*) die "destination must be outside the repository" ;; esac

# One private recording run folder (default ~/Movies/Butler Playwright/local/<sha>/...): videos, traces, reports, logs.
# shellcheck source=scripts/recording-env.sh
BUTLER_RECORDING_LANE=family-alpha BUTLER_RECORDING_SPEC=119 . "$REPO/scripts/recording-env.sh"
RUN="$BUTLER_RECORDING_RUN_DIR"; EVIDENCE="$RUN/evidence-119"
mkdir -p -m 700 "$EVIDENCE" "$RUN/logs"
STATE="$(mktemp -d "${TMPDIR:-/tmp}/s119-state.XXXXXX")"   # env file with throwaway passwords, fixture, public CA; outside the repository, removed at the end
say "run folder (recordings, reports, logs): $RUN"

# The synthetic copy-restricted PDF: generated here, never taken from a path the caller names.
PDF="$STATE/synthetic-restricted.pdf"
python3 -I "$HERE/make_fixture.py" "$REPO" "$PDF" || die "could not generate the synthetic fixture"
PDF_SHA="$(shasum -a 256 "$PDF" | cut -d' ' -f1)"; PDF_BYTES="$(wc -c < "$PDF" | tr -d ' ')"
[ "$(head -c 5 "$PDF")" = "%PDF-" ] || die "the fixture is not a PDF"
[ "$PDF_BYTES" -gt 0 ] && [ "$PDF_BYTES" -le 131072 ] || die "the fixture must be non-empty and use the small JSON upload path (<= 128 KiB)"

# Shell variables override the env file: clear every inherited one (docs/LOCAL_FOLDER_PILOT.md step 1).
RECORDING_ARGS=()
while IFS= read -r line; do RECORDING_ARGS+=("$line"); done < <(python3 "$REPO/scripts/recording.py" docker-args)
for v in $(env | sed -n 's/^\(BUTLER_[A-Z0-9_]*\)=.*/\1/p' | sed '/^BUTLER_RECORDING/d;/^BUTLER_RECORDINGS_DIR$/d'); do unset "$v"; done
unset COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES

rand() { openssl rand -hex 32; }
OWNER_PASSWORD="$(rand)"; OPERATOR_PASSWORD="$(rand)"
TEMP_ROOT_ID=00000000-0000-0000-0000-000000000000   # the documented placeholder: Compose needs a value before init prints the real id
{
  echo "BUTLER_ENV=family_alpha"
  echo "BUTLER_POSTGRES_DB=$DATABASE"
  echo "BUTLER_POSTGRES_USER=butler"
  echo "BUTLER_POSTGRES_PASSWORD=$(rand)"
  echo "BUTLER_RUNTIME_PASSWORD=$(rand)"
  echo "BUTLER_HTTP_PORT=$HTTP_PORT"
  echo "BUTLER_HTTPS_PORT=$HTTPS_PORT"
  echo "BUTLER_AUTH_ORIGIN=$ORIGIN"
  echo "BUTLER_SPEECH_ENABLED=false"
  echo "BUTLER_FILING_FOLDER_HOST_PATH=$DEST"
  echo "BUTLER_FILING_FOLDER_ALLOWED_SHA256="   # empty: a family installation has no fixture list
  echo "BUTLER_FILING_FOLDER_ROOT_ID=$TEMP_ROOT_ID"
  echo "BUTLER_FILING_FOLDER_MODE=family_alpha"
  echo "BUTLER_ISOLATED_SUBNET=172.29.249.0/28"
  echo "BUTLER_ISOLATED_IP_RANGE=172.29.249.8/29"
  echo "BUTLER_ISOLATED_PROXY_IP=172.29.249.2"
} > "$STATE/pilot.env"
chmod 600 "$STATE/pilot.env"

# No answers-synthetic.override.yml (not needed) and never mvp01-owner.override.yml (its synthetic ledger worker is not part of a family installation).
pilot() {
  docker compose --env-file "$STATE/pilot.env" -p "$PROJECT" \
    -f "$REPO/infra/core/compose.yml" -f "$REPO/infra/core/pdf-ingestion.override.yml" \
    -f "$REPO/infra/core/local-folder-pilot.override.yml" -f "$REPO/infra/core/mvp01-isolated.override.yml" \
    -f "$SHARED/network.override.yml" "$@"
}

{ docker network inspect $(docker network ls -q) > "$STATE/networks.json" &&
  docker ps -a --format json > "$STATE/containers.json" &&
  docker volume ls --format json > "$STATE/volumes.json" &&
  python3 -I "$SHARED/check_stack.py" inventory "$PROJECT" "$HTTP_PORT" "$HTTPS_PORT" "$STATE/networks.json" "$STATE/containers.json" "$STATE/volumes.json"
} || die "pinned networks, ports or project name are not free; nothing was started"
rm -f "$STATE/networks.json" "$STATE/containers.json" "$STATE/volumes.json"
pilot --profile '*' config --format json | python3 -I "$SHARED/check_stack.py" config "$DEST" "$HTTP_PORT" "$HTTPS_PORT" || die "rendered Compose configuration was refused; nothing was started"
say "preflight passed (head $HEAD_SHA, BUTLER_ENV=family_alpha everywhere, runtime role, pinned networks, loopback ports $HTTP_PORT/$HTTPS_PORT, empty destination, fixture $PDF_BYTES bytes)"

# ---------------------------------------------------------------- teardown, always
STARTED=0 ACTIVATED=0 OPERATOR=""
teardown() {
  status=$?
  set +e
  if [ "$STARTED" = 1 ]; then
    for svc in api filing_folder_worker pdf_worker caddy; do pilot logs --no-color --tail 300 "$svc" > "$RUN/logs/$svc.log" 2>&1; done
    if [ "$ACTIVATED" = 1 ]; then
      pilot run --rm -T filing_folder_authority python -m app.folder_authority revoke --database "$DATABASE" --operator "$OPERATOR" --decision revoke_folder_writes > "$RUN/logs/revoke.log" 2>&1
    fi
    pilot down --volumes --remove-orphans > "$RUN/logs/down.log" 2>&1
    say "project $PROJECT removed (its volumes too; the destination directory was not touched)"
  fi
  rm -rf "$STATE"
  butler_recording_index
  exit "$status"
}
trap teardown EXIT

# ---------------------------------------------------------------- docs/LOCAL_FOLDER_PILOT.md step 2: mark the folder, then stop
STARTED=1   # from here on a failure also removes this project's networks and volumes
say "marking the destination (docs/LOCAL_FOLDER_PILOT.md step 2)"
pilot run --rm -T --no-deps --build --user 0:0 --cap-add CHOWN --entrypoint sh filing_folder_init -c 'chown 10001:10001 /var/lib/butler-filing-folder' > "$RUN/logs/init-chown.log" 2>&1 || { cat "$RUN/logs/init-chown.log" >&2; die "could not prepare the destination owner"; }
pilot run --rm -T --no-deps filing_folder_init > "$RUN/logs/init.log" 2>&1 || { cat "$RUN/logs/init.log" >&2; die "folder init failed; do not reuse this directory"; }
ROOT_ID="$(sed -n 's/.*"root_id": *"\([0-9a-f-]\{36\}\)".*/\1/p' "$RUN/logs/init.log" | head -n 1)"
[ -n "$ROOT_ID" ] && [ "$ROOT_ID" != "$TEMP_ROOT_ID" ] || die "init printed no usable root id"
sed -i.bak "s/^BUTLER_FILING_FOLDER_ROOT_ID=.*/BUTLER_FILING_FOLDER_ROOT_ID=$ROOT_ID/" "$STATE/pilot.env" && rm -f "$STATE/pilot.env.bak"
! grep -q "$TEMP_ROOT_ID" "$STATE/pilot.env" || die "the temporary root id is still in the env file"
pilot --profile '*' config --quiet
say "destination marked; root id $ROOT_ID"

# ---------------------------------------------------------------- build and start without the folder worker
pilot build > "$RUN/logs/build.log" 2>&1 || { tail -n 40 "$RUN/logs/build.log" >&2; die "build failed"; }
pilot up -d --wait --wait-timeout 300 api web caddy pdf_worker > "$RUN/logs/up.log" 2>&1 || { tail -n 40 "$RUN/logs/up.log" >&2; die "stack did not become healthy"; }
VERSION="$(pilot exec -T postgres psql -U butler -d "$DATABASE" -Atc 'SELECT version_num FROM alembic_version')"
[ "$VERSION" = g121_care_journal_provisional ] || die "database is at migration '$VERSION', not g121_care_journal_provisional"
ROLE="$(pilot exec -T postgres psql -U butler -d "$DATABASE" -Atc "SELECT rolname || ':super=' || rolsuper::text || ':bypassrls=' || rolbypassrls::text FROM pg_roles WHERE rolname='butler_runtime'")"
[ "$ROLE" = "butler_runtime:super=false:bypassrls=false" ] || die "runtime role is '$ROLE'"
say "disposable database at migration $VERSION; runtime role $ROLE"

# ---------------------------------------------------------------- explicit seed/bootstrap: users, activation, folder worker
OPERATOR="$(S119_OWNER_PASSWORD="$OWNER_PASSWORD" S119_OPERATOR_PASSWORD="$OPERATOR_PASSWORD" pilot run --rm -T -e S119_OWNER_PASSWORD -e S119_OPERATOR_PASSWORD migrate python - < "$HERE/seed.py" | tail -n 1)"
printf '%s' "$OPERATOR" | grep -Eq '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' || die "provisioning did not return an operator id"
pilot run --rm -T filing_folder_authority python -m app.folder_authority activate --database "$DATABASE" --operator "$OPERATOR" --decision activate_folder_writes > "$RUN/logs/activate.log" 2>&1 || { cat "$RUN/logs/activate.log" >&2; die "activation failed"; }
ACTIVATED=1
pilot up -d filing_folder_worker > "$RUN/logs/worker-up.log" 2>&1 || die "folder worker did not start"
say "synthetic users created, folder writes activated, folder worker started"

# ---------------------------------------------------------------- trust only this run's public development CA
trust() {
  rm -f "$STATE/root.crt"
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
}
trust

# ---------------------------------------------------------------- the real-browser cases, in the Node 26 browser container
IMAGE="butler-family-alpha-browser:$(shasum -a 256 "$REPO/frontend/package-lock.json" | cut -c1-12)"
say "building the Node 26 browser image $IMAGE (locked Playwright; cached after the first build)"
docker build -q -t "$IMAGE" -f "$SHARED/Dockerfile" "$REPO/frontend" > "$RUN/logs/browser-image.log" 2>&1 || { tail -n 40 "$RUN/logs/browser-image.log" >&2; die "browser image build failed"; }
[ "$(docker run --rm "$IMAGE" node -p 'process.versions.node.split(".")[0]')" = 26 ] || die "browser image is not Node 26"
browser() {   # browser <phase>; the container sees the destination read-only and writes only under /recordings
  docker run --rm --shm-size 1g --cap-drop ALL --cap-add DAC_OVERRIDE --security-opt no-new-privileges \
    --add-host host.docker.internal:host-gateway \
    "${RECORDING_ARGS[@]}" \
    -v "$REPO/frontend/family-alpha:/work/frontend/family-alpha:ro" \
    -v "$REPO/frontend/recording.config.ts:/work/frontend/recording.config.ts:ro" \
    -v "$STATE/root.crt:/case/root.crt:ro" -v "$PDF:/case/synthetic-restricted.pdf:ro" -v "$DEST:/destination:ro" \
    -e BUTLER_BROWSER_TESTS=1 -e "BUTLER_E2E_ORIGIN=$ORIGIN" -e NODE_EXTRA_CA_CERTS=/case/root.crt \
    -e S119_ENV=family_alpha -e S119_RUN=/recordings/evidence-119 -e "S119_REPORT=/recordings/evidence-119/report-$1.json" -e "S119_PHASE=$1" \
    -e "S119_SPKI_LIST=$SPKI_LIST" -e S119_HOST_ALIAS=host.docker.internal \
    -e "S119_HEAD=$HEAD_SHA" -e S119_PDF=/case/synthetic-restricted.pdf -e "S119_PDF_SHA256=$PDF_SHA" -e "S119_PDF_BYTES=$PDF_BYTES" \
    -e S119_DESTINATION=/destination -e "S119_ROOT_ID=$ROOT_ID" -e S119_OWNER_PASSWORD \
    "$IMAGE" npx --no-install playwright test --config family-alpha/original-filing.config.ts 2>&1 | tee "$RUN/logs/playwright-$1.log"
  return "${PIPESTATUS[0]}"
}
FAIL=0
TITLE_FILE="File original: encrypted upload, exact consent, real folder worker, unchanged bytes, replay on family_alpha"
TITLE_RESTART="File original: after a full stack restart the receipt, the filed copy and the original are unchanged on family_alpha"
export S119_OWNER_PASSWORD="$OWNER_PASSWORD"

say "case 1: the actual File original action (video and trace are always on)"
set +e; browser file; PLAYWRIGHT_FILE=$?; set -e
if [ "$PLAYWRIGHT_FILE" != 0 ]; then say "FAIL case 1 exited $PLAYWRIGHT_FILE"; FAIL=1; fi
python3 -I "$HERE/verify_report.py" "$EVIDENCE/report-file.json" "$RUN" "$TITLE_FILE" || FAIL=1
FILES_BEFORE="$(find "$DEST" -type f ! -path "$DEST/.evidence/*" ! -name '.butler-*')"
INODE_BEFORE="$(printf '%s' "$FILES_BEFORE" | head -n 1 | xargs -I{} stat -f '%i' {} 2>/dev/null || true)"

# ---------------------------------------------------------------- restart the whole stack (containers, database and workers), keep every volume
if [ "$FAIL" = 0 ]; then
  started() { for s in postgres api filing_folder_worker pdf_worker caddy; do printf '%s=%s\n' "$s" "$(docker inspect -f '{{.State.StartedAt}}' "$(pilot ps -aq "$s")")"; done; }
  started > "$RUN/started-before-restart.txt"
  say "restarting the whole stack (stop, then start; volumes and the destination are kept)"
  pilot stop > "$RUN/logs/stop.log" 2>&1 || { cat "$RUN/logs/stop.log" >&2; die "stack did not stop"; }
  sleep 3
  pilot up -d --wait --wait-timeout 300 api web caddy pdf_worker filing_folder_worker > "$RUN/logs/restart-up.log" 2>&1 || { tail -n 40 "$RUN/logs/restart-up.log" >&2; die "stack did not become healthy after the restart"; }
  started > "$RUN/started-after-restart.txt"
  if paste -d'|' "$RUN/started-before-restart.txt" "$RUN/started-after-restart.txt" | awk -F'|' '$1==$2{bad=1} END{exit bad?0:1}'; then say "FAIL a service was not restarted (see started-*.txt)"; FAIL=1; fi
  trust
  say "case 2: after the restart"
  set +e; browser restart; PLAYWRIGHT_RESTART=$?; set -e
  if [ "$PLAYWRIGHT_RESTART" != 0 ]; then say "FAIL case 2 exited $PLAYWRIGHT_RESTART"; FAIL=1; fi
  python3 -I "$HERE/verify_report.py" "$EVIDENCE/report-restart.json" "$RUN" "$TITLE_RESTART" || FAIL=1
else
  say "case 2 not run: case 1 did not pass"
fi

# ---------------------------------------------------------------- independent checks outside the browser container
FILES="$(find "$DEST" -type f ! -path "$DEST/.evidence/*" ! -name '.butler-*')"
{ echo "files filed in the destination (excluding marker, lock, authority file and .evidence proofs):"; echo "$FILES"; } | tee "$RUN/destination-listing.txt"
if [ "$(printf '%s\n' "$FILES" | sed '/^$/d' | wc -l | tr -d ' ')" = 1 ]; then
  GOT="$(shasum -a 256 "$FILES" | cut -d' ' -f1)"; SIZE="$(wc -c < "$FILES" | tr -d ' ')"
  say "on this host: sha256 $GOT, $SIZE bytes (fixture: $PDF_SHA, $PDF_BYTES bytes)"
  [ "$GOT" = "$PDF_SHA" ] && [ "$SIZE" = "$PDF_BYTES" ] || { say "FAIL the filed copy differs from the uploaded fixture"; FAIL=1; }
  cmp -s "$FILES" "$PDF" || { say "FAIL cmp: the filed copy is not byte-identical"; FAIL=1; }
  case "$FILES" in "$DEST"/invoices/originals/*.pdf) ;; *) say "FAIL the copy is not under invoices/originals/"; FAIL=1 ;; esac
  INODE_AFTER="$(stat -f '%i' "$FILES" 2>/dev/null || true)"
  [ -n "$INODE_BEFORE" ] && [ "$INODE_BEFORE" = "$INODE_AFTER" ] || { say "FAIL the filed copy is not the same file before and after the restart"; FAIL=1; }
else
  say "FAIL expected exactly one filed copy"; FAIL=1
fi
ROWS="$(pilot exec -T postgres psql -U butler -d "$DATABASE" -Atc "SELECT state || ' ' || destination || ' ' || (attempts>=1)::text FROM filing_executions" 2>"$RUN/logs/db-rows.err" || true)"
printf '%s\n' "$ROWS" > "$RUN/filing-rows.txt"
[ "$ROWS" = "filed local_folder true" ] || { say "FAIL the durable filing rows are not exactly one filed local_folder row (see filing-rows.txt)"; FAIL=1; }
pilot exec -T postgres psql -U butler -d "$DATABASE" -Atc "SELECT environment || ' ' || event_type || ' ' || result_status || ' x' || count(*) FROM audit_events WHERE event_type LIKE 'filing.%' GROUP BY environment, event_type, result_status ORDER BY 1" > "$RUN/audit-filing.txt" 2>&1 || FAIL=1
if grep -v '^family_alpha ' "$RUN/audit-filing.txt" | grep -q .; then say "FAIL a filing audit event carries another environment value (see audit-filing.txt)"; FAIL=1; fi
for event in filing.consent_mismatch filing.source_changed filing.replayed; do
  grep -q "^family_alpha $event " "$RUN/audit-filing.txt" || { say "FAIL no $event event was audited"; FAIL=1; }
done
if [ "$FAIL" = 0 ]; then say "PASS Spec 119 File original case at $HEAD_SHA"; else say "FAILED; evidence is in $RUN"; fi
say "evidence: $RUN (evidence-119/report-*.json and evidence.json, logs/, videos and traces, destination-listing.txt, filing-rows.txt, audit-filing.txt, started-*.txt)"
exit "$FAIL"
