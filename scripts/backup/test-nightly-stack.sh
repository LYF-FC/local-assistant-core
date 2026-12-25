#!/usr/bin/env bash
# Real-stack test of scripts/backup/nightly.sh (spec 125): run it against the RUNNING DISPOSABLE compose stack of
# scripts/test-containers.sh (project butler-ci, synthetic data), with a real pg_dump, a real `pg_restore --list`, the
# real `alembic heads` of the api image and a synthetic age key pair made here. Called from test-containers.sh.
# It refuses to run against anything but that disposable project.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ "${BUTLER_ENV:-}" == test && "${COMPOSE_PROJECT_NAME:-}" == butler-ci ]] || { echo 'refusing: not the disposable CI stack' >&2; exit 2; }
command -v age >/dev/null && command -v age-keygen >/dev/null || { echo 'age and age-keygen are required' >&2; exit 2; }

T=$(mktemp -d)
PG=$(docker ps --filter label=com.docker.compose.project=butler-ci --filter label=com.docker.compose.service=postgres --filter status=running --format '{{.ID}}')
[[ -n "$PG" && "$PG" != *$'\n'* ]] || { echo 'expected exactly one running disposable postgres container' >&2; exit 2; }
DB_USER=$(docker exec "$PG" printenv POSTGRES_USER)
DB_NAME=$(docker exec "$PG" printenv POSTGRES_DB)
psql_q() { docker exec "$PG" psql -U "$DB_USER" -d "${2:-$DB_NAME}" -At -c "$1"; }
LIVE=$(psql_q 'select version_num from alembic_version')
restore_revision() { psql_q "update alembic_version set version_num = '$LIVE'" >/dev/null; }
cleanup() {
  status=$?
  set +e
  restore_revision
  docker exec "$PG" dropdb -U "$DB_USER" --if-exists backup_scratch >/dev/null 2>&1
  rm -rf "$T"
  exit "$status"
}
trap cleanup EXIT

age-keygen -o "$T/identity.txt" 2>/dev/null
age-keygen -y "$T/identity.txt" >"$T/recipients.txt"
echo 'SYNTHETIC_SETTING=1' >"$T/settings.env"
export BACKUP_OUTPUT_DIR="$T/out"
export BACKUP_AGE_RECIPIENT_FILE="$T/recipients.txt"
export BACKUP_COMPOSE_PROJECT=butler-ci
export BACKUP_FILE_PATHS="$T/settings.env"

# 1. A real backup of the real stack.
FINAL=$(bash scripts/backup/nightly.sh)
[[ -f "$FINAL/manifest.json" && -f "$FINAL/db.dump.age" && -f "$FINAL/files.tar.age" ]]
python3 -I - "$FINAL" "$LIVE" <<'PY'
import hashlib, json, sys
final, live = sys.argv[1:3]
m = json.load(open(final + "/manifest.json"))
assert m["database"]["migration_live"] == live == m["database"]["migration_deployed_head"], m["database"]
for f in m["files"]:
    assert hashlib.sha256(open(final + "/" + f["name"], "rb").read()).hexdigest() == f["sha256"], f["name"]
PY

# 2. The encrypted dump decrypts with the synthetic key and restores into a scratch database of the same server.
age -d -i "$T/identity.txt" -o "$T/plain.dump" "$FINAL/db.dump.age"
docker exec -i "$PG" pg_restore --list <"$T/plain.dump" >/dev/null
docker exec "$PG" createdb -U "$DB_USER" backup_scratch
docker exec -i "$PG" pg_restore -U "$DB_USER" -d backup_scratch --no-owner <"$T/plain.dump" >/dev/null 2>&1 || true
[[ "$(psql_q 'select version_num from alembic_version' backup_scratch)" == "$LIVE" ]]

# 3. A database that is not at the deployed head is a loud failure with nothing new in the output folder.
BEFORE=$(find "$T/out" -maxdepth 1 -name 'butler-backup-*' | wc -l)
psql_q "update alembic_version set version_num = '0000_synthetic_mismatch'" >/dev/null
sleep 1
if bash scripts/backup/nightly.sh >/dev/null 2>"$T/mismatch.err"; then echo 'mismatch was not refused' >&2; exit 1; fi
restore_revision
grep -q '0000_synthetic_mismatch' "$T/mismatch.err"
[[ "$(find "$T/out" -maxdepth 1 -name 'butler-backup-*' | wc -l)" == "$BEFORE" ]]
grep -q '"exit_code": 3' "$T/out/.state/failures.jsonl"
echo 'Nightly backup stack test verified'
