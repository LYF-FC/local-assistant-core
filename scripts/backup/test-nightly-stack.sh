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
  psql_q 'drop table if exists public.drill_synthetic_notes' >/dev/null 2>&1
  rm -rf "$T"
  exit "$status"
}
trap cleanup EXIT
# bash 3.2 (macOS) does not stop on a failed bare [[ ... ]] under set -e, so every such check ends in || check_failed.
check_failed() { echo "check failed at line ${BASH_LINENO[0]}" >&2; exit 1; }

age-keygen -o "$T/identity.txt" 2>/dev/null
age-keygen -y "$T/identity.txt" >"$T/recipients.txt"
echo 'SYNTHETIC_SETTING=1' >"$T/settings.env"
export BACKUP_OUTPUT_DIR="$T/out"
export BACKUP_AGE_RECIPIENT_FILE="$T/recipients.txt"
export BACKUP_COMPOSE_PROJECT=butler-ci
export BACKUP_FILE_PATHS="$T/settings.env"
# WPC-3: a synthetic stand-in for the public Caddy CA file, and a folder standing in for the NAS share.
printf -- '-----BEGIN CERTIFICATE-----\nU1lOVEhFVElD\n-----END CERTIFICATE-----\n' >"$T/family-ca.crt"
mkdir "$T/nas"
export BACKUP_CADDY_CA_FILE="$T/family-ca.crt"
export BACKUP_NAS_FOLDER="$T/nas"
obs() { psql_q "select count(*) from public.recovery_observations where kind = 'backup_recorded' and outcome = '$1'"; }
[[ "$(obs succeeded)" == 0 && "$(obs failed)" == 0 ]] || check_failed # the rows are append-only: this disposable stack is the only place they may be made

# WPC-5: a small synthetic table for the restore drill to compare (the rest of this stack keeps changing: workers,
# the success row written after the dump). It is dropped again at exit; this is not a migration.
psql_q "create table public.drill_synthetic_notes (id integer primary key, body text, noted_at timestamptz); insert into public.drill_synthetic_notes values (1, 'synthetic one', '2026-01-02 03:04:05+00'), (2, null, '2026-02-03 04:05:06.789+00'), (3, 'ünïcode synthetic', null)" >/dev/null

# 1. A real backup of the real stack.
FINAL=$(bash scripts/backup/nightly.sh)
[[ -f "$FINAL/manifest.json" && -f "$FINAL/db.dump.age" && -f "$FINAL/files.tar.age" ]] || check_failed
python3 -I - "$FINAL" "$LIVE" <<'PY'
import hashlib, json, sys
final, live = sys.argv[1:3]
m = json.load(open(final + "/manifest.json"))
assert m["database"]["migration_live"] == live == m["database"]["migration_deployed_head"], m["database"]
for f in m["files"]:
    assert hashlib.sha256(open(final + "/" + f["name"], "rb").read()).hexdigest() == f["sha256"], f["name"]
PY

# 1b. WPC-3: the job wrote one succeeded row through its own connection, the NAS copy matches, the CA file is archived.
[[ "$(obs succeeded)" == 1 && "$(obs failed)" == 0 ]] || check_failed
[[ "$(psql_q "select count(*) from public.recovery_observations where kind = 'backup_recorded' and outcome = 'succeeded' and recorded_at >= now() - interval '48 hours'")" == 1 ]] || check_failed
diff -r "$FINAL" "$T/nas/$(basename "$FINAL")"
age -d -i "$T/identity.txt" "$FINAL/files.tar.age" | tar -tf - | grep -Fxq -- "${T#/}/family-ca.crt"

# 2. The encrypted dump decrypts with the synthetic key and restores into a scratch database of the same server.
age -d -i "$T/identity.txt" -o "$T/plain.dump" "$FINAL/db.dump.age"
docker exec -i "$PG" pg_restore --list <"$T/plain.dump" >/dev/null
docker exec "$PG" createdb -U "$DB_USER" backup_scratch
docker exec -i "$PG" pg_restore -U "$DB_USER" -d backup_scratch --no-owner <"$T/plain.dump" >/dev/null 2>&1 || true
[[ "$(psql_q 'select version_num from alembic_version' backup_scratch)" == "$LIVE" ]] || check_failed

# 2b. WPC-5: the restore drill restores this backup into its own throwaway server and compares the synthetic table and the
# migration table with this live stack. Then a change in the live table must make the comparison fail (exit 5).
export DRILL_COMPARE_PROJECT=butler-ci
export DRILL_COMPARE_TABLES=public.alembic_version,public.drill_synthetic_notes
bash scripts/backup/restore-drill.sh --backup "$FINAL" --identity "$T/identity.txt" --report "$T/drill.json"
python3 -I - "$T/drill.json" "$LIVE" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
assert r["result"] == "passed" and r["failed_step"] is None, r
assert r["comparison"]["status"] == "identical" and r["comparison"]["tables_compared"] == 2, r["comparison"]
assert r["facts"]["restored_revision"] == sys.argv[2] and r["facts"]["restored_rows_total"] == 4, r["facts"]
assert r["quarantine"] == "not_done" and all(s["status"] == "ok" for s in r["steps"]), r
PY
[[ -z "$(docker ps -aq --filter label=butler.restore-drill=1)" ]] || check_failed # the throwaway server was removed
psql_q "insert into public.drill_synthetic_notes values (4, 'added after the backup', now())" >/dev/null
status=0
bash scripts/backup/restore-drill.sh --backup "$FINAL" --identity "$T/identity.txt" --report "$T/drill-differs.json" 2>/dev/null || status=$?
[[ "$status" == 5 ]] || check_failed
python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1])); assert r["comparison"]["row_count_differs"] == ["public.drill_synthetic_notes"], r["comparison"]' "$T/drill-differs.json"
psql_q "delete from public.drill_synthetic_notes where id = 4" >/dev/null
unset DRILL_COMPARE_PROJECT DRILL_COMPARE_TABLES
[[ -z "$(docker ps -aq --filter label=butler.restore-drill=1)" ]] || check_failed

# 3. A database that is not at the deployed head is a loud failure with nothing new in the output folder.
BEFORE=$(find "$T/out" -maxdepth 1 -name 'butler-backup-*' | wc -l)
psql_q "update alembic_version set version_num = '0000_synthetic_mismatch'" >/dev/null
sleep 1
if bash scripts/backup/nightly.sh >/dev/null 2>"$T/mismatch.err"; then echo 'mismatch was not refused' >&2; exit 1; fi
restore_revision
grep -q '0000_synthetic_mismatch' "$T/mismatch.err"
[[ "$(find "$T/out" -maxdepth 1 -name 'butler-backup-*' | wc -l)" == "$BEFORE" ]] || check_failed
grep -q '"exit_code": 3' "$T/out/.state/failures.jsonl"
# WPC-3: the failed run is also a (failed) observation row, and it did not add a succeeded one.
[[ "$(obs failed)" == 1 && "$(obs succeeded)" == 1 ]] || check_failed
echo 'Nightly backup stack test verified'
