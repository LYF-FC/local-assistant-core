#!/usr/bin/env bash
# Script-level test of scripts/backup/nightly.sh (spec 125). Synthetic data only.
#
# A fake `docker` on PATH stands in for the running containers: it answers the label lookup, the revision queries,
# `alembic heads`, `pg_dump` and `pg_restore --list` from files in a temporary folder. It proves the script's own
# logic (lookup, revision gate, verify-before-rename, no partial output, manifest, encryption with a real `age`).
# It does NOT prove that real pg_dump/pg_restore accept each other's bytes: that is the job of
# scripts/backup/test-nightly-stack.sh against a real disposable stack.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd -P)
SCRIPT="$ROOT/scripts/backup/nightly.sh"
command -v age >/dev/null && command -v age-keygen >/dev/null || { echo 'age and age-keygen are required' >&2; exit 2; }
T=$(mktemp -d)
cleanup() { [[ -f "$FAKE/hold.pid" ]] && kill "$(cat "$FAKE/hold.pid")" 2>/dev/null || true; rm -rf "$T"; }
trap cleanup EXIT
SHIM="$T/shim"
FAKE="$T/fake"
mkdir -p "$SHIM" "$FAKE"

cat >"$SHIM/docker" <<'FAKEDOCKER'
#!/usr/bin/env bash
# Fake docker. State in $FAKE: containers (id service project), live_rev, head, damage, hold.
set -euo pipefail
case "$1" in
  ps)
    service="" project=""
    for a in "$@"; do
      case "$a" in
        label=com.docker.compose.service=*) service=${a##*service=} ;;
        label=com.docker.compose.project=*) project=${a##*project=} ;;
      esac
    done
    while read -r id svc prj; do
      [[ "$svc" == "$service" ]] || continue
      [[ -z "$project" || "$prj" == "$project" ]] || continue
      echo "$id"
    done <"$FAKE/containers"
    ;;
  inspect)
    for id; do :; done
    case "$*" in
      *Labels*) awk -v id="$id" '$1==id {print $3}' "$FAKE/containers" ;;
      *.Image*) echo "sha256:0000000000000000000000000000000000000000000000000000000000000001" ;;
    esac
    ;;
  exec)
    shift
    [[ "$1" == -i ]] && shift
    shift # container id
    case "$1" in
      printenv) case "$2" in POSTGRES_USER) echo butler ;; POSTGRES_DB) echo butler_synthetic ;; esac ;;
      psql) cat "$FAKE/live_rev" ;;
      alembic) echo "$(cat "$FAKE/head") (head)" ;;
      pg_dump)
        if [[ -f "$FAKE/hold" ]]; then
          echo $$ >"$FAKE/hold.pid"
          : >"$FAKE/hold.started"
          while [[ -f "$FAKE/hold" ]]; do sleep 0.2; done
        fi
        if [[ -f "$FAKE/damage" ]]; then printf 'NOTADUMP synthetic'; else printf 'PGDMP synthetic dump of alembic_version and family tables\n'; fi
        ;;
      pg_restore)
        input=$(cat)
        [[ "$input" == PGDMP* ]] || { echo 'pg_restore: error: unsupported version in file header' >&2; exit 1; }
        printf ';\n; Archive created at synthetic\n1; 1259 1 TABLE public alembic_version butler\n2; 1259 2 TABLE public notes butler\n'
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
mkdir -p "$T/src"
echo 'SYNTHETIC_SETTING=1' >"$T/src/settings.env"
echo 'synthetic note' >"$T/src/note.txt"

PASS=0
FAILED=0
ok() { PASS=$((PASS + 1)); echo "ok - $1"; }
bad() { FAILED=$((FAILED + 1)); echo "NOT OK - $1" >&2; }
check() { # description command...
  local d=$1
  shift
  if "$@"; then ok "$d"; else bad "$d"; fi
}

reset_stack() {
  rm -f "$FAKE"/hold "$FAKE"/hold.* "$FAKE"/damage
  printf 'c-pg1 postgres stackone\nc-api1 api stackone\n' >"$FAKE/containers"
  echo 0056_synthetic_head >"$FAKE/live_rev"
  echo 0056_synthetic_head >"$FAKE/head"
}
run() { # extra env assignments via env; output dir fresh unless OUT already set
  env PATH="$SHIM:$PATH" FAKE="$FAKE" BACKUP_OUTPUT_DIR="$OUT" BACKUP_AGE_RECIPIENT_FILE="$T/recipients.txt" \
    BACKUP_FILE_PATHS="$T/src/settings.env
$T/src/note.txt" BACKUP_APP_REPO="$ROOT" "$@" bash "$SCRIPT"
}
# Background start whose pid IS the script (exec), so signals reach it directly.
run_bg() {
  ( exec env PATH="$SHIM:$PATH" FAKE="$FAKE" BACKUP_OUTPUT_DIR="$OUT" BACKUP_AGE_RECIPIENT_FILE="$T/recipients.txt" \
      BACKUP_FILE_PATHS="$T/src/note.txt" BACKUP_APP_REPO="$ROOT" bash "$SCRIPT" >/dev/null 2>&1 ) &
  RUNPID=$!
}
nfinals() { local n; n=$(find "$OUT" -maxdepth 1 -name 'butler-backup-*' | wc -l | tr -d ' '); echo "$n"; }
failures() { [[ -f "$OUT/.state/failures.jsonl" ]] && wc -l <"$OUT/.state/failures.jsonl" | tr -d ' ' || echo 0; }

# 1. Happy path ------------------------------------------------------------------------------------------------------
reset_stack
OUT="$T/out1"
FINAL=$(run) && rc=0 || rc=$?
check "happy path exits 0" test "$rc" = 0
check "exactly one finished folder" test "$(nfinals)" = 1
check "no staging left" test -z "$(ls -A "$OUT/.state/staging")"
check "no lock left" test ! -e "$OUT/.state/running.lock"
check "output files are the expected four" test "$(LC_ALL=C ls "$FINAL" | tr '\n' ' ')" = "SHA256SUMS db.dump.age files.tar.age manifest.json "
check "no plaintext in the finished folder" test -z "$(find "$FINAL" -type f ! -name '*.age' ! -name manifest.json ! -name SHA256SUMS)"
check "checksum file verifies" bash -c "cd '$FINAL' && (shasum -a 256 -c SHA256SUMS >/dev/null 2>&1 || sha256sum -c SHA256SUMS >/dev/null 2>&1)"
check "dump decrypts to the synthetic dump" test "$(age -d -i "$T/identity.txt" "$FINAL/db.dump.age" | head -c 5)" = PGDMP
check "files archive decrypts and holds the synthetic files" bash -c "age -d -i '$T/identity.txt' '$FINAL/files.tar.age' | tar -tf - | grep -q 'note.txt'"
check "archive holds no absolute path" bash -c "! age -d -i '$T/identity.txt' '$FINAL/files.tar.age' | tar -tf - | grep -q '^/'"
check "manifest fields and hashes reproduce" python3 -I - "$FINAL" "$ROOT" <<'PY'
import hashlib, json, subprocess, sys
final, root = sys.argv[1:3]
m = json.load(open(final + "/manifest.json"))
assert m["format"] == 1 and m["name"].startswith("butler-backup-")
assert m["created_utc"].endswith("Z") and m["started_utc"].endswith("Z")
assert m["application"]["commit"] == subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()
assert m["database"]["migration_live"] == m["database"]["migration_deployed_head"] == "0056_synthetic_head" and m["database"]["match"] is True
assert [f["name"] for f in m["files"]] == ["db.dump.age", "files.tar.age"]
for f in m["files"]:
    data = open(final + "/" + f["name"], "rb").read()
    assert f["bytes"] == len(data) and f["sha256"] == hashlib.sha256(data).hexdigest(), f["name"]
PY
check "no failure recorded on success" test "$(failures)" = 0

# 2. A second run is fine and keeps the first --------------------------------------------------------------------
sleep 1
run >/dev/null && rc=0 || rc=$?
check "second run exits 0" test "$rc" = 0
check "two finished folders" test "$(nfinals)" = 2

# 3. Revision mismatch: loud failure, recorded, nothing in the output folder ----------------------------------------
reset_stack
echo 0055_older_revision >"$FAKE/live_rev"
OUT="$T/out3"
run >/dev/null 2>"$T/err3" && rc=0 || rc=$?
check "revision mismatch exits 3" test "$rc" = 3
check "revision mismatch is said on stderr with both values" bash -c "grep -q '0055_older_revision' '$T/err3' && grep -q '0056_synthetic_head' '$T/err3'"
check "revision mismatch leaves no finished folder" test "$(nfinals)" = 0
check "revision mismatch leaves no staging" test -z "$(ls -A "$OUT/.state/staging")"
check "revision mismatch is recorded" test "$(failures)" = 1
check "the record names both revisions" python3 -I -c "
import json,sys
r=json.loads(open('$OUT/.state/failures.jsonl').readline())
assert r['exit_code']==3 and r['live_revision']=='0055_older_revision' and r['deployed_head']=='0056_synthetic_head', r"
# A head newer than any list we might have hardcoded is accepted when the database matches it (no static allowlist).
echo 0099_future_head >"$FAKE/head"
echo 0099_future_head >"$FAKE/live_rev"
OUT="$T/out3b"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "an unlisted but matching revision is accepted" test "$rc" = 0

# 4. Damaged dump detected before the rename --------------------------------------------------------------------------
reset_stack
: >"$FAKE/damage"
OUT="$T/out4"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "damaged dump exits 4" test "$rc" = 4
check "damaged dump leaves no finished folder" test "$(nfinals)" = 0
check "damaged dump is recorded" test "$(failures)" = 1

# 5. Configuration and lookup failures --------------------------------------------------------------------------------
reset_stack
OUT="$T/out5"
run BACKUP_AGE_RECIPIENT_FILE="$T/missing.txt" >/dev/null 2>&1 && rc=0 || rc=$?
check "missing recipient file exits 2" test "$rc" = 2
grep -q 'AGE-SECRET-KEY' "$T/identity.txt"
run BACKUP_AGE_RECIPIENT_FILE="$T/identity.txt" >/dev/null 2>&1 && rc=0 || rc=$?
check "a private key given as recipient file is refused" test "$rc" = 2
run BACKUP_FILE_PATHS="$T/src/does-not-exist" >/dev/null 2>&1 && rc=0 || rc=$?
check "a missing configured path exits 2" test "$rc" = 2
printf 'c-pg1 postgres stackone\nc-api1 api stackone\nc-pg2 postgres stacktwo\nc-api2 api stacktwo\n' >"$FAKE/containers"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "two stacks without a project name exits 2" test "$rc" = 2
run BACKUP_COMPOSE_PROJECT=stacktwo >/dev/null 2>&1 && rc=0 || rc=$?
check "naming the project resolves the ambiguity" test "$rc" = 0
printf 'c-api1 api stackone\n' >"$FAKE/containers"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "no running postgres container exits 2" test "$rc" = 2
check "nothing finished when the lookup failed" test "$(nfinals)" = 1

# 6. Killed mid-run: nothing in the output folder -------------------------------------------------------------------
reset_stack
OUT="$T/out6"
: >"$FAKE/hold"
run_bg
for _ in $(seq 1 100); do [[ -f "$FAKE/hold.started" ]] && break; sleep 0.1; done
check "the run reached the dump step" test -f "$FAKE/hold.started"
check "staging exists while running" test -n "$(ls -A "$OUT/.state/staging")"
check "no finished folder while running" test "$(nfinals)" = 0
# The fake's own sleeping process id is in hold.pid; a real docker client is killed by the same group signal.
kill -TERM "$RUNPID"
kill "$(cat "$FAKE/hold.pid")" 2>/dev/null || true
wait "$RUNPID" 2>/dev/null && rc=0 || rc=$?
rm -f "$FAKE/hold"
check "terminated run exits non-zero" test "$rc" != 0
check "terminated run leaves no finished folder" test "$(nfinals)" = 0
check "terminated run removes its staging and lock" test -z "$(ls -A "$OUT/.state/staging")" -a ! -e "$OUT/.state/running.lock"
check "terminated run is recorded" test "$(failures)" = 1

# 7. SIGKILL: no cleanup can run; still nothing finished, and the next run recovers -------------------------------------
reset_stack
OUT="$T/out7"
: >"$FAKE/hold"
run_bg
for _ in $(seq 1 100); do [[ -f "$FAKE/hold.started" ]] && break; sleep 0.1; done
kill -KILL "$RUNPID"
kill "$(cat "$FAKE/hold.pid")" 2>/dev/null || true
wait "$RUNPID" 2>/dev/null || true
rm -f "$FAKE/hold" "$FAKE/hold.started" "$FAKE/hold.pid"
check "killed (SIGKILL) run leaves no finished folder" test "$(nfinals)" = 0
check "killed run leaves only hidden staging" test -n "$(ls -A "$OUT/.state/staging")"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "the next run takes over the stale lock and succeeds" test "$rc" = 0
check "the next run removed the old staging and made one finished folder" bash -c "test -z \"\$(ls -A '$OUT/.state/staging')\" && test '$(nfinals)' = 1"

# 8. A live lock is respected ------------------------------------------------------------------------------------------
reset_stack
OUT="$T/out8"
mkdir -p "$OUT/.state/running.lock"
sleep 30 &
SLEEPER=$!
echo "$SLEEPER" >"$OUT/.state/running.lock/pid"
run >/dev/null 2>&1 && rc=0 || rc=$?
kill "$SLEEPER" 2>/dev/null || true
check "a run held by a live process exits 5" test "$rc" = 5
check "the other run's lock is untouched" test -d "$OUT/.state/running.lock"

# 9. The script text keeps its promises ------------------------------------------------------------------------------
check "no worktree or family path in the script" bash -c "! grep -E 'butler-family-alpha|\\.codex/worktrees|launchctl|LaunchAgents' '$SCRIPT'"
check "no migration list in the script" bash -c "! grep -E '0054|0055|0056' '$SCRIPT'"
check "script parses under bash -n" bash -n "$SCRIPT"
check "stack test parses under bash -n" bash -n "$ROOT/scripts/backup/test-nightly-stack.sh"

echo "passed: $PASS, failed: $FAILED"
[[ "$FAILED" == 0 ]]
