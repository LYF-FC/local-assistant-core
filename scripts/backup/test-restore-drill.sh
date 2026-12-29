#!/usr/bin/env bash
# Script-level test of scripts/backup/restore-drill.sh (spec 125, WPC-5). Synthetic data only.
#
# A fake `docker` on PATH stands in for the throwaway PostgreSQL container and for a live stack; `age` and `age-keygen`
# are real. It proves the drill's own logic: verification before anything starts, decryption into pipes (no plaintext on
# disk), the container's isolation flags, cleanup, exit codes, the comparison and the report. It does NOT prove that a
# real `pg_restore` accepts a real dump from a pipe or that the inventory SQL runs: that is
# scripts/backup/test-restore-drill-stack.sh against a real disposable stack (CI only; not run here).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd -P)
DRILL="$ROOT/scripts/backup/restore-drill.sh"
command -v age >/dev/null && command -v age-keygen >/dev/null || { echo 'age and age-keygen are required' >&2; exit 2; }
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
T=$(cd "$T" && pwd -P)
SHIM="$T/shim"
FAKE="$T/fake"
TMPD="$T/tmp"
mkdir -p "$SHIM" "$FAKE" "$TMPD" "$T/backups"

cat >"$SHIM/docker" <<'FAKEDOCKER'
#!/usr/bin/env bash
# Fake docker. State in $FAKE.
set -euo pipefail
echo "$*" >>"$FAKE/calls"
case "$1" in
  run)
    echo "$*" >"$FAKE/run.args"
    : >"$FAKE/started"
    echo c-drill-id
    ;;
  rm) : >"$FAKE/removed" ;;
  logs) cat "$FAKE/server.log" 2>/dev/null || true ;;
  ps)
    service="" project=""
    for a in "$@"; do
      case "$a" in
        label=com.docker.compose.service=*) service=${a##*service=} ;;
        label=com.docker.compose.project=*) project=${a##*project=} ;;
      esac
    done
    [[ "$service" == postgres && "$project" == livestack ]] && echo c-src || true
    ;;
  exec)
    shift
    while [[ "$1" == -* ]]; do case "$1" in -e) shift 2 ;; *) shift ;; esac; done
    target=$1
    shift
    case "$1" in
      pg_isready | createdb) ;;
      printenv) case "$2" in POSTGRES_USER) echo butler ;; POSTGRES_DB) echo butler_synthetic ;; esac ;;
      pg_restore)
        input=$(cat)
        if [[ "$2" == --list ]]; then
          [[ "$input" == PGDMP* ]] || { echo 'pg_restore: error: unsupported version in file header' >&2; exit 1; }
          printf ';\n; Archive\n1; 1259 1 TABLE public alembic_version butler\n2; 1259 2 TABLE public notes butler\n'
        else
          if [[ -f "$FAKE/restore_fail" ]]; then
            echo 'pg_restore: error: could not execute query: ERROR:  duplicate key (secret-row-value)' >&2
            echo 'ERROR:  23505: duplicate key (secret-row-value)' >"$FAKE/server.log"
            exit 1
          fi
          # A dump whose policies are TO <role>: the real server refuses them when the role does not exist.
          if [[ -f "$FAKE/needs_role" ]] && ! grep -qx "$(cat "$FAKE/needs_role")" "$FAKE/roles" 2>/dev/null; then
            for _ in 1 2 3; do
              echo "pg_restore: error: could not execute query: ERROR:  role \"$(cat "$FAKE/needs_role")\" does not exist" >&2
              echo "ERROR:  42704: role \"$(cat "$FAKE/needs_role")\" does not exist" >>"$FAKE/server.log"
            done
            exit 1
          fi
          printf '%s' "$input" >"$FAKE/restored.dump"
        fi
        ;;
      psql)
        sql=""
        while [[ $# -gt 0 ]]; do
          if [[ "$1" == -c ]]; then sql=$2; break; fi
          shift
        done
        printf '%s\n----\n' "$sql" >>"$FAKE/sql.log"
        case "$sql" in
          "create role "*" nologin") printf '%s\n' "$sql" | sed 's/^create role "\(.*\)" nologin$/\1/' >>"$FAKE/roles" ;;
          *"from alembic_version"*) cat "$FAKE/restored_rev" ;;
          *auth_sessions*) [[ ! -f "$FAKE/no_sessions" ]] || exit 1; echo 3 ;;
          *pg_tables*) if [[ "$target" == c-src ]]; then cat "$FAKE/inventory_source.tsv"; else cat "$FAKE/inventory_restored.tsv"; fi ;;
          *) echo "fake docker: unexpected sql" >&2; exit 99 ;;
        esac
        ;;
      *) echo "fake docker: unexpected exec $*" >&2; exit 99 ;;
    esac
    ;;
  *) echo "fake docker: unexpected $*" >&2; exit 99 ;;
esac
FAKEDOCKER
chmod +x "$SHIM/docker"

age-keygen -o "$T/identity.txt" 2>/dev/null
age-keygen -y "$T/identity.txt" >"$T/recipients.txt"
age-keygen -o "$T/other-identity.txt" 2>/dev/null
SECRET_MARK=$(grep -o 'AGE-SECRET-KEY-[A-Z0-9]*' "$T/identity.txt" | head -1)
printf 'SYNTHETIC-FILE-CONTENT\n' >"$T/note.txt"

# make_backup NAME [dump text]: a finished backup folder as nightly.sh would leave it (real age, synthetic bytes).
make_backup() {
  local d="$T/backups/$1"
  rm -rf "$d"
  mkdir -p "$d"
  printf '%s' "${2:-PGDMP synthetic dump of alembic_version and notes}" >"$T/plain.dump"
  age -R "$T/recipients.txt" -o "$d/db.dump.age" "$T/plain.dump"
  tar -cf "$T/files.tar" -C "$T" note.txt
  age -R "$T/recipients.txt" -o "$d/files.tar.age" "$T/files.tar"
  (
    cd "$d"
    python3 -I - <<'PY'
import hashlib, json, os
files = []
for name, kind in (("db.dump.age", "database_dump"), ("files.tar.age", "files_archive")):
    data = open(name, "rb").read()
    files.append({"name": name, "kind": kind, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "checked": "synthetic"})
m = {"format": 1, "name": "butler-backup-20261225T000000Z", "started_utc": "2026-12-25T00:00:00Z", "created_utc": "2026-12-25T00:00:01Z",
     "application": {"commit": "0123456789abcdef0123456789abcdef01234567", "working_tree_dirty": False, "api_image": "sha256:synthetic"},
     "database": {"name": "butler_synthetic", "migration_live": "0056_synthetic_head", "migration_deployed_head": "0056_synthetic_head", "match": True},
     "compose_project": "synthetic", "configured_file_paths": 1, "caddy_ca_included": False, "files": files}
json.dump(m, open("manifest.json", "w"), indent=2, sort_keys=True)
PY
    for f in db.dump.age files.tar.age manifest.json; do printf '%s  %s\n' "$(shasum -a 256 "$f" | cut -d' ' -f1)" "$f"; done >SHA256SUMS
  )
}

PASS=0
FAILED=0
ok() { PASS=$((PASS + 1)); echo "ok - $1"; }
bad() { FAILED=$((FAILED + 1)); echo "NOT OK - $1" >&2; }
check() { local d=$1; shift; if "$@"; then ok "$d"; else bad "$d"; fi; }

reset() {
  rm -rf "$FAKE" "$TMPD"
  mkdir -p "$FAKE" "$TMPD"
  echo 0056_synthetic_head >"$FAKE/restored_rev"
  printf 'public.alembic_version\t1\tAAA\npublic.notes\t3\tBBB\n' >"$FAKE/inventory_restored.tsv"
  cp "$FAKE/inventory_restored.tsv" "$FAKE/inventory_source.tsv"
}
drill() { # [ENV=VALUE ...] -- args...  ->  $STATUS, $T/out.json, $T/err.txt
  local envs=()
  while [[ "$1" != -- ]]; do envs+=("$1"); shift; done
  shift
  STATUS=0
  env PATH="$SHIM:$PATH" FAKE="$FAKE" TMPDIR="$TMPD" ${envs[@]+"${envs[@]}"} bash "$DRILL" "$@" >"$T/out.json" 2>"$T/err.txt" || STATUS=$?
}
jq_() { python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' "$T/out.json" "$1"; }

make_backup good
cp -R "$T/backups/good" "$T/backups/good.keep"

# ---- 1. happy path -----------------------------------------------------------------------------------------------
reset
drill -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a good backup passes (exit 0)' test "$STATUS" = 0
check 'report says passed' test "$(jq_ 'd["result"]')" = passed
check 'every step is ok' test "$(jq_ 'all(s["status"]=="ok" for s in d["steps"]) and len(d["steps"]) >= 8')" = True
check 'the restored revision equals the manifest' test "$(jq_ 'd["facts"]["restored_revision"]')" = 0056_synthetic_head
check 'tables and rows are counted' test "$(jq_ '(d["facts"]["restored_tables"], d["facts"]["restored_rows_total"])')" = '(2, 4)'
check 'the unrevoked session count is reported' test "$(jq_ 'd["facts"]["unrevoked_platform_sessions_in_restore"]')" = 3
check 'the dump reached pg_restore byte for byte (decrypted into a pipe)' cmp -s "$FAKE/restored.dump" "$T/plain.dump"
check 'the file archive was listed' test "$(jq_ 'd["facts"]["file_archive_entries"]')" = 1
check 'the report states the quarantine was not done' test "$(jq_ 'd["quarantine"]')" = not_done
check 'comparison was not requested' test "$(jq_ 'd["comparison"]["status"]')" = not_requested
check 'the throwaway container has no network' grep -q -e '--network none' "$FAKE/run.args"
check 'the throwaway container has no published port and no mount' bash -c '! grep -q -e " -p " -e "--publish" -e " -v " -e "--volume" -e "--mount" "$1"' _ "$FAKE/run.args"
check 'the throwaway container was removed with its volumes' test -f "$FAKE/removed"
check 'no plaintext was left in the temporary folder' test -z "$(ls -A "$TMPD")"
check 'the identity is not in the report or the log' bash -c '! grep -q "$1" "$2" "$3"' _ "$SECRET_MARK" "$T/out.json" "$T/err.txt"
check 'the live database was not contacted without a compare request' bash -c '! grep -q "c-src" "$1"' _ "$FAKE/calls"
check 'the backup folder is unchanged' diff -r "$T/backups/good" "$T/backups/good.keep"

reset
drill -- --backup "$T/backups/good" --identity "$T/identity.txt" --report "$T/report.json"
check 'a report file is written' test -s "$T/report.json"
check 'the report file is private' test "$(python3 -I -c 'import os,sys; print(oct(os.stat(sys.argv[1]).st_mode & 0o777)[2:])' "$T/report.json")" = 600
check 'standard output is empty when a report file is named' test ! -s "$T/out.json"
rm -f "$T/report.json"

# ---- 2. the backup does not verify: nothing is started --------------------------------------------------------------
reset
drill -- --backup "$T/backups/good" --identity "$T/other-identity.txt"
check 'the wrong identity exits 3' test "$STATUS" = 3
check 'the wrong identity names the failed step in the report' test "$(jq_ 'd["failed_step"]')" = verify_dump
check 'the container is still removed after a failure' test -f "$FAKE/removed"

make_backup flipped
python3 -I - "$T/backups/flipped/db.dump.age" <<'PY'
import sys
b = bytearray(open(sys.argv[1], "rb").read())
b[-3] ^= 1
open(sys.argv[1], "wb").write(b)
PY
reset
drill -- --backup "$T/backups/flipped" --identity "$T/identity.txt"
check 'a changed dump file exits 3' test "$STATUS" = 3
check 'it failed at the first step' test "$(jq_ 'd["failed_step"]')" = verify_files
check 'no container was started for a backup that does not verify' test ! -e "$FAKE/started"

make_backup badsums
sed -i.bak 's/^[0-9a-f]\{8\}/00000000/' "$T/backups/badsums/SHA256SUMS" && rm -f "$T/backups/badsums/SHA256SUMS.bak"
reset
drill -- --backup "$T/backups/badsums" --identity "$T/identity.txt"
check 'a wrong SHA256SUMS exits 3' test "$STATUS" = 3

make_backup damaged 'NOTADUMP synthetic'
reset
drill -- --backup "$T/backups/damaged" --identity "$T/identity.txt"
check 'a dump pg_restore cannot read exits 3 (hashes agree, content is bad)' test "$STATUS" = 3
check 'it failed at the dump check' test "$(jq_ 'd["failed_step"]')" = verify_dump
check 'nothing was restored' test ! -e "$FAKE/restored.dump"

rm -rf "$T/backups/missing-manifest"
cp -R "$T/backups/good" "$T/backups/missing-manifest"
rm "$T/backups/missing-manifest/manifest.json"
reset
drill -- --backup "$T/backups/missing-manifest" --identity "$T/identity.txt"
check 'a backup without a manifest is refused (exit 2)' test "$STATUS" = 2

# ---- 3. the restore fails or lands on another revision ----------------------------------------------------------------
reset
: >"$FAKE/restore_fail"
drill -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a failing pg_restore exits 4' test "$STATUS" = 4
check 'the server messages (which can quote data) are not printed' bash -c '! grep -q secret-row-value "$1" "$2"' _ "$T/err.txt" "$T/out.json"
check 'the failing restore is in the report' test "$(jq_ 'd["failed_step"]')" = restore
check 'the container is removed after the failed restore' test -f "$FAKE/removed"
check 'the failure names the error count per SQLSTATE' grep -q 'SQLSTATE: 23505 x1' "$T/err.txt"

# ---- 3b. roles the dump's policies refer to (real Butler dumps hold "CREATE POLICY ... TO butler") ---------------------
reset
drill -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'the default stand-in roles are created before the restore' test "$(tr '\n' ' ' <"$FAKE/roles")" = 'butler butler_runtime '
check 'they are created without login and without a password' bash -c 'grep -c "nologin" "$1" | grep -qx 2 && ! grep -qi -e password -e superuser -e createdb -e " login" "$1"' _ "$FAKE/sql.log"
check 'roles are created in the throwaway server only' bash -c '! grep -q "create role" "$1" || ! grep -q "c-src" "$1"' _ "$FAKE/calls"

reset
echo butler >"$FAKE/needs_role"
drill -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a dump that needs the default role restores' test "$STATUS" = 0

reset
echo other_owner >"$FAKE/needs_role"
drill -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a dump that needs a role nobody created fails (exit 4)' test "$STATUS" = 4
check 'the missing role is named' grep -q 'missing role(s): other_owner' "$T/err.txt"
check 'the errors are counted per SQLSTATE' grep -q 'SQLSTATE: 42704 x3' "$T/err.txt"
check 'the failure is not ignored: the report fails at the restore step' test "$(jq_ '(d["result"], d["failed_step"])')" = "('failed', 'restore')"

reset
echo other_owner >"$FAKE/needs_role"
drill DRILL_ROLES=butler,other_owner -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'naming that role in DRILL_ROLES makes the same dump restore' test "$STATUS" = 0

reset
echo 0001_another_revision >"$FAKE/restored_rev"
drill -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a restore at another revision exits 4' test "$STATUS" = 4
check 'it names both revisions' grep -q '0001_another_revision' "$T/err.txt"

reset
: >"$FAKE/no_sessions"
drill -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a restore without a readable sessions table still passes and says unknown' test "$STATUS-$(jq_ 'd["facts"]["unrevoked_platform_sessions_in_restore"]')" = 0-unknown

# ---- 4. comparison with a live stack ----------------------------------------------------------------------------------
reset
drill DRILL_COMPARE_PROJECT=livestack -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'identical data passes the comparison' test "$STATUS" = 0
check 'the comparison says identical over 2 tables' test "$(jq_ '(d["comparison"]["status"], d["comparison"]["tables_compared"])')" = "('identical', 2)"

reset
drill DRILL_COMPARE_PROJECT=livestack DRILL_COMPARE_TABLES=public.notes,public.alembic_version -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a table list is applied to both inventories as a filter' test "$(grep -c "in ('public.notes','public.alembic_version')" "$FAKE/sql.log")" = 2

reset
printf 'public.alembic_version\t1\tAAA\npublic.notes\t5\tCCC\npublic.extra\t1\tDDD\n' >"$FAKE/inventory_source.tsv"
drill DRILL_COMPARE_PROJECT=livestack -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a difference exits 5' test "$STATUS" = 5
check 'the report names the differing table and the table only in the live database' test "$(jq_ '(d["comparison"]["row_count_differs"], d["comparison"]["tables_only_in_live"])')" = "(['public.notes'], ['public.extra'])"
check 'the result is failed at the compare step' test "$(jq_ '(d["result"], d["failed_step"])')" = "('failed', 'compare')"

reset
printf 'public.alembic_version\t1\tAAA\npublic.notes\t3\tZZZ\n' >"$FAKE/inventory_source.tsv"
drill DRILL_COMPARE_PROJECT=livestack -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'same counts but a different content hash exits 5' test "$STATUS" = 5
check 'the report names the table with the different content' test "$(jq_ 'd["comparison"]["content_hash_differs"]')" = "['public.notes']"

reset
printf 'public.alembic_version\t1\tAAA\npublic.notes\t3\t-\n' >"$FAKE/inventory_source.tsv"
drill DRILL_COMPARE_PROJECT=livestack -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a table too large to hash is compared by row count only and listed' test "$STATUS-$(jq_ 'd["comparison"]["compared_by_row_count_only"]')" = "0-['public.notes']"

reset
drill DRILL_COMPARE_PROJECT=nosuchstack -- --backup "$T/backups/good" --identity "$T/identity.txt"
check 'a compare project with no running database exits 2' test "$STATUS" = 2
check 'the container is removed then too' test -f "$FAKE/removed"

# ---- 5. configuration refusals ---------------------------------------------------------------------------------------
refuses() { # description, then env and args as for drill
  local d=$1
  shift
  reset
  drill "$@"
  check "refused (exit 2): $d" test "$STATUS" = 2
  check "nothing started after: $d" test ! -e "$FAKE/started"
}
refuses 'no arguments' --
refuses 'missing backup folder' -- --backup "$T/backups/none" --identity "$T/identity.txt"
refuses 'missing identity' -- --backup "$T/backups/good" --identity "$T/none.txt"
refuses 'public recipient file given as identity' -- --backup "$T/backups/good" --identity "$T/recipients.txt"
mkdir -p "$T/backups/inside"
cp -R "$T/backups/good/." "$T/backups/inside/"
cp "$T/identity.txt" "$T/backups/inside/identity.txt"
refuses 'identity kept inside the backup folder' -- --backup "$T/backups/inside" --identity "$T/backups/inside/identity.txt"
: >"$T/exists.json"
refuses 'report file that exists' -- --backup "$T/backups/good" --identity "$T/identity.txt" --report "$T/exists.json"
refuses 'a table name that is not schema.table' DRILL_COMPARE_PROJECT=livestack "DRILL_COMPARE_TABLES=notes;drop" -- --backup "$T/backups/good" --identity "$T/identity.txt"
refuses 'a table list without a project' DRILL_COMPARE_TABLES=public.notes -- --backup "$T/backups/good" --identity "$T/identity.txt"
refuses 'a bad row cap' DRILL_HASH_MAX_ROWS=lots -- --backup "$T/backups/good" --identity "$T/identity.txt"
refuses 'a role list with a quoted or odd name' 'DRILL_ROLES=butler;drop' -- --backup "$T/backups/good" --identity "$T/identity.txt"
refuses 'the postgres role as a stand-in' DRILL_ROLES=butler,postgres -- --backup "$T/backups/good" --identity "$T/identity.txt"
refuses 'a pg_ role as a stand-in' DRILL_ROLES=pg_monitor -- --backup "$T/backups/good" --identity "$T/identity.txt"
refuses 'an unknown argument' -- --frobnicate

# ---- 6. text checks --------------------------------------------------------------------------------------------------
check 'the drill names no family folder, no checkout path and no live launchd job' bash -c '! grep -n -e butler-family-alpha/ -e Developer/local-assistant-core -e /Users/ -e launchctl "$1"' _ "$DRILL"
check 'the drill never writes a decrypted dump to a file' bash -c '! grep -n -e "age -d[^|]*-o " -e "> *\"\$WORK/db.dump" "$1"' _ "$DRILL"

echo "passed: $PASS, failed: $FAILED"
[[ "$FAILED" == 0 ]] || exit 1
