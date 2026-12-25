#!/usr/bin/env bash
# Nightly encrypted backup of a RUNNING Butler compose stack (spec 125).
#
# What it does, in order: find the running postgres and api containers by their compose labels, compare the
# database's live migration revision with the deployed application's own head (mismatch = loud failure), dump the
# database, check the dump with `pg_restore --list`, archive the configured files, encrypt both to the age
# recipient(s), write a manifest, and only then rename the finished folder into the output folder.
#
# Everything is built in a hidden staging folder under the output folder. A folder named `butler-backup-<UTC>` in
# the output folder is therefore always complete and verified; a killed run leaves at most a hidden staging folder
# that the next run removes. The script reads only PUBLIC age recipients; it never holds, opens or prints a private
# key. It uses `docker exec` as the database owner inside the postgres container (no password, no host database
# client). It touches no launchd job and no worktree path.
#
# Bash 3.2 compatible (macOS system bash).
set -euo pipefail
umask 077

# Exit codes: 1 unexpected, 2 configuration/lookup, 3 migration revision mismatch, 4 verification, 5 another run active.
OUT=${BACKUP_OUTPUT_DIR:-}
RECIPIENTS=${BACKUP_AGE_RECIPIENT_FILE:-}
PROJECT=${BACKUP_COMPOSE_PROJECT:-}
FILE_PATHS=${BACKUP_FILE_PATHS:-}
APP_REPO=${BACKUP_APP_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)}

STATE=""
STAGE=""
LOCK=""
CHILD=""
STARTED_UTC=$(date -u +%Y-%m-%dT%H:%M:%SZ)
NAME="butler-backup-$(date -u +%Y%m%dT%H%M%SZ)"

log() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }

# One JSON line per failed run, so a failure is on record even when nobody reads the terminal.
record_failure() { # code reason [live] [expected]
  [[ -n "$STATE" && -d "$STATE" ]] || return 0
  F_TIME=$(date -u +%Y-%m-%dT%H:%M:%SZ) F_STARTED=$STARTED_UTC F_CODE=$1 F_REASON=$2 F_LIVE=${3:-} F_EXPECTED=${4:-} \
    python3 -I -c 'import json, os
e = os.environ
print(json.dumps({"time_utc": e["F_TIME"], "started_utc": e["F_STARTED"], "exit_code": int(e["F_CODE"]),
                  "reason": e["F_REASON"], "live_revision": e["F_LIVE"] or None, "deployed_head": e["F_EXPECTED"] or None},
                 sort_keys=True))' >>"$STATE/failures.jsonl" 2>/dev/null || true
  : >"$STATE/recorded.$$"
}

fail() { # code message [live] [expected]
  local code=$1
  shift
  log "FAILED: $1"
  record_failure "$code" "$1" "${2:-}" "${3:-}"
  exit "$code"
}

cleanup() {
  local status=$?
  trap - EXIT
  if [[ -n "$CHILD" ]]; then kill "$CHILD" 2>/dev/null || true; fi
  if [[ -n "$STAGE" && -d "$STAGE" ]]; then rm -rf "$STAGE"; fi
  if [[ -n "$LOCK" && -d "$LOCK" ]]; then rm -rf "$LOCK"; fi
  # fail() may have run in a command-substitution subshell; its marker file tells us the failure is on record.
  if [[ "$status" != 0 && -n "$STATE" && ! -e "$STATE/recorded.$$" ]]; then
    log "FAILED: interrupted or unexpected error (status $status)"
    record_failure "$status" "interrupted or unexpected error"
  fi
  if [[ -n "$STATE" ]]; then rm -f "$STATE/recorded.$$"; fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
trap 'exit 129' HUP

# Run a command as a child and wait for it, so a signal reaches our trap at once instead of after the child ends.
# runw INFILE OUTFILE command...   ("-" = none)
runw() {
  local in=$1 out=$2 rc=0
  shift 2
  if [[ "$in" != - && "$out" != - ]]; then "$@" <"$in" >"$out" &
  elif [[ "$in" != - ]]; then "$@" <"$in" &
  elif [[ "$out" != - ]]; then "$@" >"$out" &
  else "$@" &
  fi
  CHILD=$!
  wait "$CHILD" || rc=$?
  CHILD=""
  return "$rc"
}

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'; else shasum -a 256 "$1" | awk '{print $1}'; fi
}
size_of() { wc -c <"$1" | tr -d ' '; }

# ---- configuration (before anything is created) -----------------------------------------------------------------
[[ -n "$OUT" ]] || { log "FAILED: BACKUP_OUTPUT_DIR is required"; exit 2; }
[[ "$OUT" == /* ]] || { log "FAILED: BACKUP_OUTPUT_DIR must be an absolute path"; exit 2; }
[[ -n "$RECIPIENTS" && -r "$RECIPIENTS" ]] || { log "FAILED: BACKUP_AGE_RECIPIENT_FILE must name a readable file of public age recipients"; exit 2; }
if grep -q 'AGE-SECRET-KEY' "$RECIPIENTS"; then
  log "FAILED: the recipient file contains a private key; give only public recipients"
  exit 2
fi
grep -q '^age1' "$RECIPIENTS" || { log "FAILED: the recipient file holds no age1 public recipient"; exit 2; }
for tool in docker age python3 tar; do
  command -v "$tool" >/dev/null 2>&1 || { log "FAILED: required tool not found: $tool"; exit 2; }
done

FILES=()
RELATIVE=()
if [[ -n "$FILE_PATHS" ]]; then
  while IFS= read -r path; do
    [[ -n "$path" ]] || continue
    [[ "$path" == /* ]] || { log "FAILED: BACKUP_FILE_PATHS entries must be absolute"; exit 2; }
    [[ -e "$path" ]] || { log "FAILED: a configured backup path does not exist"; exit 2; }
    FILES+=("$path")
    RELATIVE+=("${path#/}")
  done <<EOF
$FILE_PATHS
EOF
fi

mkdir -p "$OUT"
chmod 700 "$OUT"
STATE="$OUT/.state"
mkdir -p "$STATE/staging"

# ---- single run at a time, stale leftovers removed -------------------------------------------------------------
take_lock() {
  if mkdir "$STATE/running.lock" 2>/dev/null; then
    echo $$ >"$STATE/running.lock/pid"
    LOCK="$STATE/running.lock"
    return 0
  fi
  return 1
}
if ! take_lock; then
  other=$(cat "$STATE/running.lock/pid" 2>/dev/null || true)
  if [[ -n "$other" ]] && kill -0 "$other" 2>/dev/null; then
    fail 5 "another backup run is active (pid $other)"
  fi
  log "removing a stale lock left by a run that is no longer alive"
  rm -rf "$STATE/running.lock"
  take_lock || fail 5 "could not take the run lock"
fi
# Whatever a killed earlier run left in staging is incomplete by definition.
for stale in "$STATE"/staging/*; do
  [[ -e "$stale" ]] || continue
  log "removing an unfinished staging folder from an earlier run"
  rm -rf "$stale"
done
[[ ! -e "$OUT/$NAME" ]] || fail 1 "the destination folder already exists"
STAGE="$STATE/staging/$NAME"
mkdir -m 700 "$STAGE"
WORK="$STAGE/.plain"
mkdir -m 700 "$WORK"

# ---- find the running containers by compose label --------------------------------------------------------------
find_container() { # service project -> one id on stdout
  local service=$1 project=$2 ids count
  if [[ -n "$project" ]]; then
    ids=$(docker ps --filter "label=com.docker.compose.service=$service" --filter "label=com.docker.compose.project=$project" --filter status=running --format '{{.ID}}')
  else
    ids=$(docker ps --filter "label=com.docker.compose.service=$service" --filter status=running --format '{{.ID}}')
  fi
  count=$(printf '%s\n' "$ids" | grep -c . || true)
  [[ "$count" == 1 ]] || fail 2 "expected exactly one running '$service' container${project:+ in project '$project'}, found $count (set BACKUP_COMPOSE_PROJECT)"
  printf '%s\n' "$ids"
}
PG=$(find_container postgres "$PROJECT") || exit $?
if [[ -z "$PROJECT" ]]; then
  PROJECT=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$PG")
fi
API=$(find_container api "$PROJECT") || exit $?
log "stack: project '$PROJECT'"

DB_USER=$(docker exec "$PG" printenv POSTGRES_USER)
DB_NAME=$(docker exec "$PG" printenv POSTGRES_DB)
[[ -n "$DB_USER" && -n "$DB_NAME" ]] || fail 2 "could not read the database name and user from the postgres container"

# ---- the revision gate: live database against the deployed application's own head ------------------------------
live_revision() {
  docker exec "$PG" psql -U "$DB_USER" -d "$DB_NAME" -At -c 'select version_num from alembic_version'
}
LIVE=$(live_revision) || fail 2 "could not read the live migration revision"
[[ -n "$LIVE" && "$LIVE" != *$'\n'* ]] || fail 3 "the live database does not report exactly one migration revision" "$LIVE"
HEADS=$(docker exec "$API" alembic heads | awk '/\(head\)/ {print $1}') || fail 2 "could not read the deployed application's migration head"
[[ -n "$HEADS" && "$HEADS" != *$'\n'* ]] || fail 3 "the deployed application does not report exactly one migration head" "$LIVE" "$HEADS"
if [[ "$LIVE" != "$HEADS" ]]; then
  fail 3 "migration revision mismatch: database is at $LIVE, the deployed application's head is $HEADS" "$LIVE" "$HEADS"
fi
log "migration revision $LIVE equals the deployed head"

# ---- application commit and image ------------------------------------------------------------------------------
if COMMIT=$(git -C "$APP_REPO" rev-parse HEAD 2>/dev/null); then
  if [[ -n "$(git -C "$APP_REPO" status --porcelain --untracked-files=no 2>/dev/null)" ]]; then DIRTY=true; else DIRTY=false; fi
else
  log "warning: no git commit found for the application folder; recording 'unknown'"
  COMMIT=unknown
  DIRTY=unknown
fi
IMAGE=$(docker inspect --format '{{.Image}}' "$API")

# ---- database dump, verified before it is encrypted -------------------------------------------------------------
log "dumping database"
runw - "$WORK/db.dump" docker exec "$PG" pg_dump -Fc -U "$DB_USER" -d "$DB_NAME" || fail 4 "pg_dump failed"
[[ -s "$WORK/db.dump" ]] || fail 4 "the dump is empty"
runw "$WORK/db.dump" "$WORK/db.list" docker exec -i "$PG" pg_restore --list || fail 4 "pg_restore --list rejected the dump"
LIST_ENTRIES=$(grep -vc '^;' "$WORK/db.list" || true)
[[ "$LIST_ENTRIES" -gt 0 ]] || fail 4 "pg_restore --list returned no entries"
grep -q 'alembic_version' "$WORK/db.list" || fail 4 "the dump does not contain the alembic_version table"
AFTER=$(live_revision) || fail 2 "could not re-read the live migration revision"
[[ "$AFTER" == "$LIVE" ]] || fail 3 "the database was migrated during the backup ($LIVE then $AFTER)" "$AFTER" "$LIVE"

# ---- files, verified before they are encrypted -----------------------------------------------------------------
TAR_ENTRIES=0
if ((${#FILES[@]} > 0)); then
  log "archiving ${#FILES[@]} configured path(s)"
  runw - - tar -cf "$WORK/files.tar" -C / -- "${RELATIVE[@]}" || fail 4 "tar failed"
  runw "$WORK/files.tar" "$WORK/files.list" tar -tf - || fail 4 "the file archive is not readable"
  TAR_ENTRIES=$(grep -c . "$WORK/files.list" || true)
  [[ "$TAR_ENTRIES" -gt 0 ]] || fail 4 "the file archive is empty"
fi

# ---- encrypt (public recipients only), then remove every plaintext ---------------------------------------------
log "encrypting"
runw - - age -R "$RECIPIENTS" -o "$STAGE/db.dump.age" "$WORK/db.dump" || fail 4 "encryption of the dump failed"
if ((${#FILES[@]} > 0)); then
  runw - - age -R "$RECIPIENTS" -o "$STAGE/files.tar.age" "$WORK/files.tar" || fail 4 "encryption of the file archive failed"
fi
rm -rf "$WORK"
for f in "$STAGE"/*.age; do
  [[ "$(head -c 22 "$f")" == "age-encryption.org/v1" ]] || fail 4 "an output file is not an age file"
done

# ---- manifest and checksums -------------------------------------------------------------------------------------
DUMP_SHA=$(sha256_of "$STAGE/db.dump.age")
DUMP_SIZE=$(size_of "$STAGE/db.dump.age")
if [[ -f "$STAGE/files.tar.age" ]]; then
  TAR_SHA=$(sha256_of "$STAGE/files.tar.age")
  TAR_SIZE=$(size_of "$STAGE/files.tar.age")
else
  TAR_SHA="" TAR_SIZE=""
fi
M_CREATED=$(date -u +%Y-%m-%dT%H:%M:%SZ) M_STARTED=$STARTED_UTC M_NAME=$NAME M_COMMIT=$COMMIT M_DIRTY=$DIRTY \
  M_IMAGE=$IMAGE M_PROJECT=$PROJECT M_DB=$DB_NAME M_REV=$LIVE M_HEAD=$HEADS M_LIST=$LIST_ENTRIES M_TAR_ENTRIES=$TAR_ENTRIES \
  M_DUMP_SHA=$DUMP_SHA M_DUMP_SIZE=$DUMP_SIZE M_TAR_SHA=$TAR_SHA M_TAR_SIZE=$TAR_SIZE M_PATHS=${#FILES[@]} \
  python3 -I -c 'import json, os
e = os.environ
files = [{"name": "db.dump.age", "kind": "database_dump", "bytes": int(e["M_DUMP_SIZE"]), "sha256": e["M_DUMP_SHA"],
          "checked": "pg_restore --list read %s entries before encryption" % e["M_LIST"]}]
if e["M_TAR_SHA"]:
    files.append({"name": "files.tar.age", "kind": "files_archive", "bytes": int(e["M_TAR_SIZE"]), "sha256": e["M_TAR_SHA"],
                  "checked": "tar -t read %s entries before encryption" % e["M_TAR_ENTRIES"]})
manifest = {
    "format": 1,
    "name": e["M_NAME"],
    "started_utc": e["M_STARTED"],
    "created_utc": e["M_CREATED"],
    "application": {"commit": e["M_COMMIT"], "working_tree_dirty": e["M_DIRTY"], "api_image": e["M_IMAGE"]},
    "database": {"name": e["M_DB"], "migration_live": e["M_REV"], "migration_deployed_head": e["M_HEAD"], "match": e["M_REV"] == e["M_HEAD"]},
    "compose_project": e["M_PROJECT"],
    "configured_file_paths": int(e["M_PATHS"]),
    "files": files,
}
print(json.dumps(manifest, indent=2, sort_keys=True))' >"$STAGE/manifest.json" || fail 4 "could not write the manifest"
(
  cd "$STAGE"
  for f in db.dump.age files.tar.age manifest.json; do
    [[ -f "$f" ]] && printf '%s  %s\n' "$(sha256_of "$f")" "$f"
  done
) >"$STAGE/SHA256SUMS" || true

# ---- the rename is the last step ---------------------------------------------------------------------------------
mv "$STAGE" "$OUT/$NAME"
STAGE=""
log "backup complete: $NAME"
printf '%s\n' "$OUT/$NAME"
