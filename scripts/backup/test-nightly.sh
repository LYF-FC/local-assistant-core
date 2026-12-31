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
      psql)
        sql=""
        while [[ $# -gt 0 ]]; do
          if [[ "$1" == -c ]]; then sql=$2; break; fi
          shift
        done
        if [[ "$sql" == *"INSERT INTO public.recovery_observations"* ]]; then
          [[ ! -f "$FAKE/obs_fail" ]] || { echo 'psql: error: connection refused' >&2; exit 2; }
          printf '%s\n' "$sql" >>"$FAKE/observations"
        else
          cat "$FAKE/live_rev"
        fi
        ;;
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
  rm -f "$FAKE"/hold "$FAKE"/hold.* "$FAKE"/damage "$FAKE"/obs_fail "$FAKE"/observations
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
# Backup folders (real directories) in $OUT, one per line, sorted: used to find the folder a run just created.
copies() { find "$OUT" -maxdepth 1 -type d -name 'butler-backup-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]T[0-9][0-9][0-9][0-9][0-9][0-9]Z' | sort; }
# The one folder created since the list in $1 was taken (empty unless exactly one is new).
new_copy() { local n; n=$(comm -13 <(printf '%s\n' "$1") <(copies)); if [[ $(printf '%s' "$n" | grep -c .) = 1 ]]; then printf '%s' "$n"; fi; }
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
sleep 1 # a finished folder is named by the second; a run in the same second would be refused for that reason instead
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

# 10. Observations: one row per run through the job's own connection ------------------------------------------------
obs_count() { # outcome -> number of rows of that outcome the fake database received
  [[ -f "$FAKE/observations" ]] || { echo 0; return; }
  grep -c "'backup_recorded', '$1')" "$FAKE/observations" || true
}
reset_stack
OUT="$T/out10a"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "a successful run exits 0" test "$rc" = 0
check "a successful run writes exactly one succeeded row" test "$(obs_count succeeded)" = 1 -a "$(obs_count failed)" = 0
check "the row carries the closed categories only (no path, time or text)" bash -c "test \"\$(cat '$FAKE/observations')\" = \"INSERT INTO public.recovery_observations (id, kind, outcome) VALUES (gen_random_uuid(), 'backup_recorded', 'succeeded')\""
reset_stack
echo 0055_older_revision >"$FAKE/live_rev"
OUT="$T/out10b"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "a revision mismatch exits 3" test "$rc" = 3
check "a revision mismatch writes one failed row and no succeeded row" test "$(obs_count failed)" = 1 -a "$(obs_count succeeded)" = 0
reset_stack
: >"$FAKE/damage"
OUT="$T/out10c"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "a damaged dump writes one failed row" test "$rc" = 4 -a "$(obs_count failed)" = 1 -a "$(obs_count succeeded)" = 0
reset_stack
OUT="$T/out10d"
: >"$FAKE/hold"
run_bg
for _ in $(seq 1 100); do [[ -f "$FAKE/hold.started" ]] && break; sleep 0.1; done
kill -TERM "$RUNPID"
kill "$(cat "$FAKE/hold.pid")" 2>/dev/null || true
wait "$RUNPID" 2>/dev/null || true
rm -f "$FAKE/hold"
check "a terminated run writes one failed row" test "$(obs_count failed)" = 1 -a "$(obs_count succeeded)" = 0
reset_stack
OUT="$T/out10e"
run BACKUP_AGE_RECIPIENT_FILE="$T/missing.txt" >/dev/null 2>&1 && rc=0 || rc=$?
check "a configuration refusal (database not yet known) writes no row" test "$rc" = 2 -a ! -e "$FAKE/observations"
printf 'c-api1 api stackone\n' >"$FAKE/containers"
run >/dev/null 2>&1 && rc=0 || rc=$?
check "no running postgres container writes no row" test "$rc" = 2 -a ! -e "$FAKE/observations"
reset_stack
: >"$FAKE/obs_fail"
OUT="$T/out10f"
run >/dev/null 2>"$T/err10f" && rc=0 || rc=$?
check "a row that cannot be written exits 7" test "$rc" = 7
check "...but the finished backup is kept" test "$(nfinals)" = 1
check "...and no failed row follows a good backup" test ! -e "$FAKE/observations"
check "...and it says so on stderr and in the failure record" bash -c "grep -q 'recovery_observations' '$T/err10f' && grep -q '\"exit_code\": 7' '$OUT/.state/failures.jsonl'"

# 11. Retention: the newest 14, never the newest verified copy, never after a failure ----------------------------------
reset_stack
OUT="$T/out11src"
SRC=$(run) || SRC=""
seed() { # n -> n valid older copies (dates in January 2026), copied from the real finished folder
  local i
  for i in $(seq 1 "$1"); do cp -R "$SRC" "$OUT/$(printf 'butler-backup-202601%02dT020000Z' "$i")"; done
}
OUT="$T/out11"
mkdir -p "$OUT"
seed 19
mkdir -p "$OUT/not-a-backup" "$OUT/butler-backup-notadate"
ln -s "$T/src" "$OUT/butler-backup-20260101T000000Z.link" 2>/dev/null || true
check "19 seeded copies are in place before the run" test "$(find "$OUT" -maxdepth 1 -name 'butler-backup-202601*T020000Z' -type d | wc -l | tr -d ' ')" = 19
reset_stack
BEFORE_RUN=$(copies)
run >/dev/null 2>&1 && rc=0 || rc=$?
NEW_COPY=$(new_copy "$BEFORE_RUN")
check "the run exits 0" test "$rc" = 0
NEWEST=$(copies | wc -l | tr -d ' ')
check "exactly 14 dated copies remain after 20" test "$NEWEST" = 14
check "the newest copy (this run) is kept" test -n "$NEW_COPY" -a -f "$NEW_COPY/manifest.json"
check "the oldest copies went and the 14th newest stays" test ! -e "$OUT/butler-backup-20260101T020000Z" -a ! -e "$OUT/butler-backup-20260106T020000Z" -a -d "$OUT/butler-backup-20260107T020000Z"
check "unrelated folders and the state folder are untouched" test -d "$OUT/not-a-backup" -a -d "$OUT/butler-backup-notadate" -a -d "$OUT/.state"
check "the success row is written before pruning" test "$(obs_count succeeded)" = 1
# A failed run never shrinks the history.
reset_stack
echo 0055_older_revision >"$FAKE/live_rev"
BEFORE=$(copies | wc -l | tr -d ' ')
sleep 1 # distinct second from the run above
run >/dev/null 2>&1 && rc=0 || rc=$?
check "a failed run exits 3" test "$rc" = 3
check "a failed run prunes nothing" test "$(copies | wc -l | tr -d ' ')" = "$BEFORE"
# The newest verified copy is protected even when damaged copies sort newer and the limit is 1.
reset_stack
OUT="$T/out11b"
mkdir -p "$OUT"
cp -R "$SRC" "$OUT/butler-backup-20991231T235959Z"
echo damaged >>"$OUT/butler-backup-20991231T235959Z/db.dump.age"
cp -R "$SRC" "$OUT/butler-backup-20260102T020000Z"
BEFORE_RUN=$(copies)
run BACKUP_KEEP_COPIES=1 >/dev/null 2>&1 && rc=0 || rc=$?
NEW_COPY=$(new_copy "$BEFORE_RUN")
check "with a limit of 1 and a damaged newer copy the run exits 0" test "$rc" = 0
check "the damaged copy is not counted as the verified one: this run's copy survives" test -n "$NEW_COPY" -a -f "$NEW_COPY/manifest.json" -a "$(copies | grep -c .)" = 2
check "the older valid copy was pruned" test ! -e "$OUT/butler-backup-20260102T020000Z"
check "the damaged newest copy is left for a person, not deleted" test -d "$OUT/butler-backup-20991231T235959Z"
# The folder can be written but not listed (macOS privacy protection, a scheduled job): never a silent success.
cat >"$SHIM/ls" <<'FAKELS'
#!/usr/bin/env bash
case "$(cat "$FAKE/ls_mode" 2>/dev/null)" in
  refused) echo 'ls: Operation not permitted' >&2; exit 1 ;;
  empty) exit 0 ;;
  *) exec /bin/ls "$@" ;;
esac
FAKELS
chmod +x "$SHIM/ls"
for mode in refused empty; do
  reset_stack
  echo "$mode" >"$FAKE/ls_mode"
  OUT="$T/out11$mode"
  mkdir -p "$OUT"
  cp -R "$SRC" "$OUT/butler-backup-20260102T020000Z"
  run BACKUP_KEEP_COPIES=1 >/dev/null 2>"$T/err11$mode" && rc=0 || rc=$?
  check "listing '$mode' exits 8" test "$rc" = 8
  check "listing '$mode' keeps the new and the old backup" test "$(copies | wc -l | tr -d ' ')" = 2
  check "listing '$mode' is recorded as exit 8" grep -q '"exit_code": 8' "$OUT/.state/failures.jsonl"
  check "listing '$mode' says why" grep -Eq 'cannot be listed|shows no backup' "$T/err11$mode"
  check "listing '$mode' writes one succeeded row and no failed row: the backup itself is good" test "$(obs_count succeeded)" = 1 -a "$(obs_count failed)" = 0
done
rm -f "$FAKE/ls_mode" "$SHIM/ls"
# A shell that ends early with status 0, as bash 3.2 can, is a failed run. The copy of the script ends before retention.
reset_stack
OUT="$T/out11early"
mkdir -p "$T/early"
sed 's/^prune_local || fail 8 .*/exit 0/' "$SCRIPT" >"$T/early/nightly.sh"
check "the copy of the script really ends early" bash -c "! cmp -s '$SCRIPT' '$T/early/nightly.sh'"
KEEP_SCRIPT=$SCRIPT
SCRIPT="$T/early/nightly.sh"
run >/dev/null 2>&1 && rc=0 || rc=$?
SCRIPT=$KEEP_SCRIPT
check "an early end with status 0 exits 1" test "$rc" = 1
check "an early end with status 0 is recorded" grep -q '"exit_code": 1' "$OUT/.state/failures.jsonl"
for bad in 0 abc -3 1.5; do
  run BACKUP_KEEP_COPIES="$bad" >/dev/null 2>&1 && rc=0 || rc=$?
  check "BACKUP_KEEP_COPIES=$bad is refused" test "$rc" = 2
done

# 12. NAS folder: empty by default, copy only, verified, never deleted from -----------------------------------------------
reset_stack
OUT="$T/out12a"
run >/dev/null 2>"$T/err12a" && rc=0 || rc=$?
check "without a NAS folder the run exits 0 and says it is local only" bash -c "test '$rc' = 0 && grep -q 'local copy only' '$T/err12a'"
reset_stack
OUT="$T/out12b"
NASDIR="$T/nas"
mkdir -p "$NASDIR"
for i in $(seq 1 20); do cp -R "$SRC" "$NASDIR/$(printf 'butler-backup-202601%02dT020000Z' "$i")"; done
FINAL=$(run BACKUP_NAS_FOLDER="$NASDIR") && rc=0 || rc=$?
check "a run with a NAS folder exits 0" test "$rc" = 0
BASE=$(basename "$FINAL")
check "the NAS holds a copy with the same files and hashes" bash -c "diff -r '$FINAL' '$NASDIR/$BASE' >/dev/null"
check "the NAS copy verifies by its own checksum file" bash -c "cd '$NASDIR/$BASE' && (shasum -a 256 -c SHA256SUMS >/dev/null 2>&1 || sha256sum -c SHA256SUMS >/dev/null 2>&1)"
check "no incoming folder is left on the NAS" test -z "$(find "$NASDIR" -maxdepth 1 -name '.incoming-*')"
check "nothing was deleted on the NAS (21 copies)" test "$(find "$NASDIR" -maxdepth 1 -name 'butler-backup-*' | wc -l | tr -d ' ')" = 21
check "the success row follows the NAS copy" test "$(obs_count succeeded)" = 1
# The copy tool fails, or yields bytes that do not hash.
cat >"$SHIM/cp" <<'FAKECP'
#!/usr/bin/env bash
case "$(cat "$FAKE/cp_mode" 2>/dev/null)" in
  fail) exit 1 ;;
  corrupt) /bin/cp "$@" && echo x >>"${@: -1}/$(basename "${@: -2:1}")" ;;
  *) exec /bin/cp "$@" ;;
esac
FAKECP
chmod +x "$SHIM/cp"
for mode in fail corrupt; do
  reset_stack
  echo "$mode" >"$FAKE/cp_mode"
  OUT="$T/out12$mode"
  NASDIR="$T/nas$mode"
  mkdir -p "$NASDIR"
  run BACKUP_NAS_FOLDER="$NASDIR" >/dev/null 2>"$T/err12$mode" && rc=0 || rc=$?
  check "NAS copy '$mode' exits 6" test "$rc" = 6
  check "NAS copy '$mode' keeps the local backup" test "$(nfinals)" = 1
  check "NAS copy '$mode' leaves nothing on the NAS" test -z "$(ls -A "$NASDIR")"
  check "NAS copy '$mode' writes a failed row and no succeeded row" test "$(obs_count failed)" = 1 -a "$(obs_count succeeded)" = 0
  check "NAS copy '$mode' is recorded as exit 6" grep -q '"exit_code": 6' "$OUT/.state/failures.jsonl"
done
rm -f "$FAKE/cp_mode"
reset_stack
OUT="$T/out12c"
run BACKUP_NAS_FOLDER="$T/no-such-share" >/dev/null 2>&1 && rc=0 || rc=$?
check "a NAS folder that does not exist is refused, not created" test "$rc" = 2 -a ! -e "$T/no-such-share"
run BACKUP_NAS_FOLDER="relative/share" >/dev/null 2>&1 && rc=0 || rc=$?
check "a relative NAS folder is refused" test "$rc" = 2
mkdir -p "$OUT/inside"
run BACKUP_NAS_FOLDER="$OUT/inside" >/dev/null 2>&1 && rc=0 || rc=$?
check "a NAS folder inside the output folder is refused" test "$rc" = 2

# 13. Caddy CA file: public certificate only, in the encrypted archive ------------------------------------------------
reset_stack
printf -- '-----BEGIN CERTIFICATE-----\nU1lOVEhFVElD\n-----END CERTIFICATE-----\n' >"$T/src/family-ca.crt"
OUT="$T/out13a"
FINAL=$(run BACKUP_CADDY_CA_FILE="$T/src/family-ca.crt") && rc=0 || rc=$?
check "a run with the Caddy CA file exits 0" test "$rc" = 0
check "the encrypted archive lists the CA file" bash -c "age -d -i '$T/identity.txt' '$FINAL/files.tar.age' | tar -tf - | grep -Fxq -- '${T#/}/src/family-ca.crt'"
check "the CA file decrypts to the same bytes" bash -c "age -d -i '$T/identity.txt' '$FINAL/files.tar.age' | tar -xOf - '${T#/}/src/family-ca.crt' | cmp -s - '$T/src/family-ca.crt'"
check "the manifest says the CA was included" python3 -I -c "
import json
assert json.load(open('$FINAL/manifest.json'))['caddy_ca_included'] is True"
OUT="$T/out13b"
FINAL=$(run) || FINAL=""
check "without the setting the manifest says no CA" python3 -I -c "
import json
assert json.load(open('$FINAL/manifest.json'))['caddy_ca_included'] is False"
KEYWORD='PRIVATE KEY' # assembled here so this file holds no literal key header; the content is not a key
printf -- '-----BEGIN EC %s-----\nU1lOVEhFVElD\n-----END EC %s-----\n' "$KEYWORD" "$KEYWORD" >"$T/src/ca.key"
echo 'not a certificate' >"$T/src/notcert.txt"
for bad in "$T/src/ca.key" "$T/src/notcert.txt" "$T/src/missing.crt" "relative.crt"; do
  run BACKUP_CADDY_CA_FILE="$bad" >/dev/null 2>&1 && rc=0 || rc=$?
  check "BACKUP_CADDY_CA_FILE=$(basename "$bad") is refused" test "$rc" = 2
done

# 9. The script text keeps its promises ------------------------------------------------------------------------------
check "no worktree or family path in the script" bash -c "! grep -E 'butler-family-alpha|\\.codex/worktrees|launchctl|LaunchAgents' '$SCRIPT'"
check "no migration list in the script" bash -c "! grep -E '0054|0055|0056' '$SCRIPT'"
check "script parses under bash -n" bash -n "$SCRIPT"
check "stack test parses under bash -n" bash -n "$ROOT/scripts/backup/test-nightly-stack.sh"

echo "passed: $PASS, failed: $FAILED"
[[ "$FAILED" == 0 ]] || exit 1
