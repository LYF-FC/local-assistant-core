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

# Exit codes: 1 unexpected, 2 configuration/lookup, 3 migration revision mismatch, 4 verification, 5 another run active,
# 6 copy to the NAS folder failed (the local backup is kept), 7 the success observation could not be written,
# 8 pruning old copies failed (the new backup is complete).
OUT=${BACKUP_OUTPUT_DIR:-}
RECIPIENTS=${BACKUP_AGE_RECIPIENT_FILE:-}
PROJECT=${BACKUP_COMPOSE_PROJECT:-}
FILE_PATHS=${BACKUP_FILE_PATHS:-}
APP_REPO=${BACKUP_APP_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)}
KEEP=${BACKUP_KEEP_COPIES:-14}
NAS=${BACKUP_NAS_FOLDER:-}
CADDY_CA=${BACKUP_CADDY_CA_FILE:-}

STATE=""
STAGE=""
LOCK=""
CHILD=""
PG=""
DB_USER=""
DB_NAME=""
OBS_DONE=""
NAS_STAGE=""
FINISHED=""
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
  # A failed run is also an observation row, so the operations view can see it. Best effort: the database may be the
  # very thing that failed. Never after the success row (OBS_DONE) and never before the database is known.
  if [[ -z "$OBS_DONE" && -n "$PG" && -n "$DB_USER" && -n "$DB_NAME" ]]; then
    record_observation failed || log "warning: could not write the failed run to recovery_observations"
  fi
}

# One append-only row through the job's own connection (the database owner inside the postgres container). Only the
# closed category goes in: no path, key, time or text. The database sets the time.
record_observation() { # succeeded|failed
  [[ "$1" == succeeded || "$1" == failed ]] || return 1
  docker exec "$PG" psql -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 -q -At \
    -c "INSERT INTO public.recovery_observations (id, kind, outcome) VALUES (gen_random_uuid(), 'backup_recorded', '$1')" >/dev/null 2>&1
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
  # Success is only what reached the last line: an error inside the shell can end bash 3.2 (macOS) with status 0.
  if [[ "$status" == 0 && -z "$FINISHED" ]]; then status=1; fi
  if [[ -n "$CHILD" ]]; then kill "$CHILD" 2>/dev/null || true; fi
  if [[ -n "$STAGE" && -d "$STAGE" ]]; then rm -rf "$STAGE"; fi
  if [[ -n "$NAS_STAGE" && -d "$NAS_STAGE" ]]; then rm -rf "$NAS_STAGE" 2>/dev/null || true; fi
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

# A finished backup folder is sound when manifest.json, the dump and SHA256SUMS exist and every listed file hashes as listed.
folder_verified() { # dir
  local dir=$1 hash name seen=0
  [[ -d "$dir" && ! -L "$dir" && -f "$dir/SHA256SUMS" && -f "$dir/manifest.json" && -f "$dir/db.dump.age" ]] || return 1
  while read -r hash name; do
    [[ -n "$hash" && -n "$name" && "$name" != */* && -f "$dir/$name" ]] || return 1
    [[ "$(sha256_of "$dir/$name")" == "$hash" ]] || return 1
    seen=$((seen + 1))
  done <"$dir/SHA256SUMS"
  [[ "$seen" -ge 2 ]]
}

# ---- configuration (before anything is created) -----------------------------------------------------------------
[[ -n "$OUT" ]] || { log "FAILED: BACKUP_OUTPUT_DIR is required"; exit 2; }
[[ "$OUT" == /* ]] || { log "FAILED: BACKUP_OUTPUT_DIR must be an absolute path"; exit 2; }
[[ -n "$RECIPIENTS" && -r "$RECIPIENTS" ]] || { log "FAILED: BACKUP_AGE_RECIPIENT_FILE must name a readable file of public age recipients"; exit 2; }
if grep -q 'AGE-SECRET-KEY' "$RECIPIENTS"; then
  log "FAILED: the recipient file contains a private key; give only public recipients"
  exit 2
fi
grep -q '^age1' "$RECIPIENTS" || { log "FAILED: the recipient file holds no age1 public recipient"; exit 2; }
[[ "$KEEP" =~ ^[0-9]+$ && "$KEEP" -ge 1 ]] || { log "FAILED: BACKUP_KEEP_COPIES must be a whole number of at least 1"; exit 2; }
if [[ -n "$CADDY_CA" ]]; then
  [[ "$CADDY_CA" == /* && -f "$CADDY_CA" ]] || { log "FAILED: BACKUP_CADDY_CA_FILE must be the absolute path of an existing file"; exit 2; }
  if grep -q 'PRIVATE KEY' "$CADDY_CA"; then
    log "FAILED: BACKUP_CADDY_CA_FILE holds a private key; give only the public certificate"
    exit 2
  fi
  grep -q 'BEGIN CERTIFICATE' "$CADDY_CA" || { log "FAILED: BACKUP_CADDY_CA_FILE holds no PEM certificate"; exit 2; }
fi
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

CA_INCLUDED=false
if [[ -n "$CADDY_CA" ]]; then
  FILES+=("$CADDY_CA")
  RELATIVE+=("${CADDY_CA#/}")
  CA_INCLUDED=true
fi

mkdir -p "$OUT"
chmod 700 "$OUT"
if [[ -n "$NAS" ]]; then
  # The NAS folder must already exist: a share that is not mounted must fail, never be created on the local disk.
  [[ "$NAS" == /* && -d "$NAS" && -w "$NAS" ]] || { log "FAILED: BACKUP_NAS_FOLDER must be an existing, writable, absolute folder (it is not created)"; exit 2; }
  NAS_REAL=$(cd "$NAS" && pwd -P)
  OUT_REAL=$(cd "$OUT" && pwd -P)
  case "$NAS_REAL/" in
    "$OUT_REAL"/*) log "FAILED: BACKUP_NAS_FOLDER must not be the output folder or inside it"; exit 2 ;;
  esac
  case "$OUT_REAL/" in
    "$NAS_REAL"/*) log "FAILED: BACKUP_OUTPUT_DIR must not be inside BACKUP_NAS_FOLDER"; exit 2 ;;
  esac
fi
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
DB_USER=$(docker exec "$PG" printenv POSTGRES_USER) || DB_USER=""
DB_NAME=$(docker exec "$PG" printenv POSTGRES_DB) || DB_NAME=""
[[ -n "$DB_USER" && -n "$DB_NAME" ]] || fail 2 "could not read the database name and user from the postgres container"
API=$(find_container api "$PROJECT") || exit $?
log "stack: project '$PROJECT'"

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
  if [[ "$CA_INCLUDED" == true ]]; then
    grep -Fxq -- "${CADDY_CA#/}" "$WORK/files.list" || fail 4 "the Caddy CA file is not in the file archive listing"
  fi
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
  M_DUMP_SHA=$DUMP_SHA M_DUMP_SIZE=$DUMP_SIZE M_TAR_SHA=$TAR_SHA M_TAR_SIZE=$TAR_SIZE M_PATHS=${#FILES[@]} M_CA=$CA_INCLUDED \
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
    "caddy_ca_included": e["M_CA"] == "true",
    "files": files,
}
print(json.dumps(manifest, indent=2, sort_keys=True))' >"$STAGE/manifest.json" || fail 4 "could not write the manifest"
(
  cd "$STAGE"
  for f in db.dump.age files.tar.age manifest.json; do
    [[ -f "$f" ]] && printf '%s  %s\n' "$(sha256_of "$f")" "$f"
  done
) >"$STAGE/SHA256SUMS" || true

# ---- the rename is the last step of making the backup -----------------------------------------------------------
mv "$STAGE" "$OUT/$NAME"
STAGE=""
log "backup complete: $NAME"

# ---- optional copy to the NAS folder (copy only: this script never deletes a finished backup there) -----------------
copy_to_nas() {
  local tmp="$NAS/.incoming-$NAME" dest="$NAS/$NAME" stale f
  [[ ! -e "$dest" ]] || return 1
  for stale in "$NAS"/.incoming-butler-backup-*; do # leftovers of a killed earlier run of this job; the share may refuse
    if [[ -d "$stale" ]]; then rm -rf "$stale" 2>/dev/null || true; fi
  done
  NAS_STAGE=$tmp
  mkdir -m 700 "$tmp" || return 1
  for f in "$OUT/$NAME"/*; do
    runw - - cp -p "$f" "$tmp/" || return 1
  done
  folder_verified "$tmp" || return 1 # the copy is read back and hashed, not assumed
  mv "$tmp" "$dest" || return 1
  NAS_STAGE=""
}
if [[ -n "$NAS" ]]; then
  log "copying to the NAS folder"
  copy_to_nas || fail 6 "the copy to the NAS folder failed or did not verify; the local backup $NAME is kept"
  log "NAS copy verified: $NAME"
else
  log "no NAS folder configured (BACKUP_NAS_FOLDER is empty): local copy only"
fi

# ---- the observation: counted only after the local folder (and the NAS copy, if configured) are complete -----------
OBS_DONE=1 # whatever happens now, never write a 'failed' row for a run that already made a good backup
record_observation succeeded || fail 7 "the backup is complete but the recovery_observations row could not be written"

# ---- retention: only after a fully successful run, never the newest verified copy ---------------------------------
prune_local() {
  local names=() listing n verified="" i=0 removed=0
  # macOS can let a scheduled job write into a folder (Documents, Desktop, Downloads) and still refuse to list it.
  listing=$(ls -1 "$OUT") || { log "the backup folder cannot be listed (on macOS: use a folder outside Documents, Desktop and Downloads)"; return 1; }
  while IFS= read -r n; do
    if [[ -d "$OUT/$n" && ! -L "$OUT/$n" ]]; then names+=("$n"); fi
  done < <(printf '%s\n' "$listing" | grep -E '^butler-backup-[0-9]{8}T[0-9]{6}Z$' | LC_ALL=C sort -r || true)
  # This run's own backup is there. bash 3.2 also takes an empty list for an unset variable, and then ends with status 0.
  ((${#names[@]} > 0)) || { log "the backup folder shows no backup, not even this one"; return 1; }
  for n in "${names[@]}"; do
    if folder_verified "$OUT/$n"; then verified=$n; break; fi
  done
  [[ -n "$verified" ]] || { log "no verified copy found: nothing was pruned"; return 1; }
  for n in "${names[@]}"; do
    i=$((i + 1))
    if ((i > KEEP)) && [[ "$n" != "$verified" ]]; then
      rm -rf -- "${OUT:?}/$n"
      removed=$((removed + 1))
    fi
  done
  log "retention: keeping the newest $KEEP, pruned $removed; newest verified copy is $verified"
}
prune_local || fail 8 "pruning old copies failed; the new backup $NAME is complete"

printf '%s\n' "$OUT/$NAME"
FINISHED=1
