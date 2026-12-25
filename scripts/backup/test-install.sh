#!/usr/bin/env bash
# Script-level test of scripts/backup/install-launchd.sh (spec 125, WPC-4). Synthetic data only.
#
# The installer runs from a THROWAWAY git repository in a temporary folder, with a fake `launchctl`, fake `docker` and
# `age` on its job PATH, and every folder it writes redirected into that temporary folder. The real launchd, the real
# LaunchAgents folder, the family folder and every key are never touched. It proves the installer's own logic (fixed
# copy at a recorded commit, same label, one job, refusals, rollback). It does NOT prove that the real launchd accepts
# the plist or fires it at 02:15: that needs the owner's Mac (spec 125 convergence.md, "not covered").
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd -P)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
T=$(cd "$T" && pwd -P)
LABEL=local.butler.family-alpha-backup

SHIM="$T/shim"
LCTL="$T/state"
mkdir -p "$SHIM" "$LCTL"
cat >"$SHIM/launchctl" <<'FAKELAUNCHCTL'
#!/usr/bin/env bash
# Fake launchctl. State: $LCTL/loaded (one label per line), $LCTL/calls (every call), $LCTL/fail_bootstrap.
set -euo pipefail
echo "$*" >>"$LCTL/calls"
touch "$LCTL/loaded"
case "$1" in
  list)
    echo 'PID Status Label'
    while read -r l; do [[ -z "$l" ]] || echo "- 0 $l"; done <"$LCTL/loaded"
    ;;
  bootout)
    l=${2##*/}
    grep -qx "$l" "$LCTL/loaded" || exit 3
    grep -vx "$l" "$LCTL/loaded" >"$LCTL/loaded.new" || true
    mv "$LCTL/loaded.new" "$LCTL/loaded"
    ;;
  bootstrap)
    [[ ! -f "$LCTL/fail_bootstrap" ]] || { echo 'Bootstrap failed: 5: Input/output error' >&2; exit 5; }
    sed -n 's|.*<string>\(local\.butler\.[a-z-]*\)</string>.*|\1|p' "$3" | head -1 >>"$LCTL/loaded"
    ;;
  *) echo "fake launchctl: unexpected $*" >&2; exit 99 ;;
esac
FAKELAUNCHCTL
printf '#!/bin/sh\nexit 0\n' >"$SHIM/docker"
printf '#!/bin/sh\nexit 0\n' >"$SHIM/age"
chmod +x "$SHIM/launchctl" "$SHIM/docker" "$SHIM/age"

# A throwaway repository holding the installer, its template and a stand-in nightly.sh.
REPO="$T/repo"
mkdir -p "$REPO/scripts/backup" "$REPO/infra/launchd"
cp "$ROOT/scripts/backup/install-launchd.sh" "$REPO/scripts/backup/"
cp "$ROOT/infra/launchd/$LABEL.plist.tmpl" "$REPO/infra/launchd/"
printf '#!/usr/bin/env bash\necho "stand-in nightly v1 $BACKUP_OUTPUT_DIR"\n' >"$REPO/scripts/backup/nightly.sh"
git_() { git -C "$REPO" -c user.name=synthetic -c user.email=synthetic@example.invalid -c commit.gpgsign=false "$@"; }
git_ init -q
git_ add -A
git_ commit -q -m one
C1=$(git_ rev-parse HEAD)

HOME_DIR="$T/home"
INSTALL="$HOME_DIR/install"
AGENTS="$HOME_DIR/LaunchAgents"
mkdir -p "$AGENTS"
echo 'age1synthetic0000000000000000000000000000000000000000000000000000' >"$T/recipients.txt"
mkdir -p "$T/out"

PASS=0
FAILED=0
ok() { PASS=$((PASS + 1)); echo "ok - $1"; }
bad() { FAILED=$((FAILED + 1)); echo "NOT OK - $1" >&2; }
check() { local d=$1; shift; if "$@"; then ok "$d"; else bad "$d"; fi; }
run() { # [ENV=VALUE ...] -- args : run the installer; stdout/stderr to $T/last.out / $T/last.err; status in $STATUS
  local envs=()
  while [[ "$1" != -- ]]; do envs+=("$1"); shift; done
  shift
  STATUS=0
  env LCTL="$LCTL" BACKUP_INSTALL_DIR="$INSTALL" BACKUP_LAUNCHD_DIR="$AGENTS" BACKUP_INSTALL_LAUNCHCTL="$SHIM/launchctl" \
    BACKUP_INSTALL_JOB_PATH="$SHIM:/usr/bin:/bin" BACKUP_OUTPUT_DIR="$T/out" BACKUP_AGE_RECIPIENT_FILE="$T/recipients.txt" \
    ${envs[@]+"${envs[@]}"} bash "$REPO/scripts/backup/install-launchd.sh" "$@" >"$T/last.out" 2>"$T/last.err" || STATUS=$?
}
reset() {
  rm -rf "$INSTALL" "$AGENTS" "$T/home"
  mkdir -p "$AGENTS"
  : >"$LCTL/loaded"
  : >"$LCTL/calls"
  rm -f "$LCTL/fail_bootstrap"
}
loaded() { grep -c -x "$LABEL" "$LCTL/loaded" || true; }
plist_field() { python3 -I -c 'import plistlib,sys; p=plistlib.load(open(sys.argv[1],"rb")); print(eval(sys.argv[2]))' "$AGENTS/$LABEL.plist" "$1"; }
nothing_written() { [[ ! -e "$INSTALL" && -z "$(ls -A "$AGENTS" 2>/dev/null)" && ! -s "$LCTL/calls" ]]; }
export LCTL

# ---- 1. dry run writes nothing, calls nothing ------------------------------------------------------------------
reset
run -- --dry-run
check 'dry run succeeds' test "$STATUS" = 0
check 'dry run wrote no folder, no plist and made no launchctl call' nothing_written
check 'dry run names the commit and the label' grep -q "$C1" "$T/last.out"

# ---- 2. fresh install -------------------------------------------------------------------------------------------
reset
run BACKUP_FILE_PATHS=$'/synthetic/one & <two>\n/synthetic/three' BACKUP_KEEP_COPIES=7 BACKUP_NAS_FOLDER=/synthetic/nas --
check 'install succeeds' test "$STATUS" = 0
REL="$INSTALL/releases/$C1"
check 'a copy exists at the recorded commit' test -f "$REL/nightly.sh"
check 'the copy is byte-identical to the committed file' cmp -s "$REL/nightly.sh" <(git_ show "$C1:scripts/backup/nightly.sh")
check 'the copy is read-only for its owner and closed to others' test "$(python3 -I -c 'import os,sys; print(oct(os.stat(sys.argv[1]).st_mode & 0o777)[2:])' "$REL/nightly.sh")" = 500
check 'the record names the commit and the SHA-256' grep -q "^commit=$C1\$" "$REL/INSTALLED"
check 'the SHA-256 in the record is right' grep -q "^sha256=$(shasum -a 256 "$REL/nightly.sh" | cut -d' ' -f1)\$" "$REL/INSTALLED"
check 'the plist label is the existing label' test "$(plist_field 'p["Label"]')" = "$LABEL"
check 'the job runs the installed copy' test "$(plist_field 'p["ProgramArguments"][1]')" = "$REL/nightly.sh"
check 'the schedule is 02:15 daily' test "$(plist_field 'p["StartCalendarInterval"]')" = "{'Hour': 2, 'Minute': 15}"
check 'the plist does not mention the repository folder' bash -c '! grep -q "$1" "$2"' _ "$REPO" "$AGENTS/$LABEL.plist"
check 'special characters and several paths survive in the plist' test "$(plist_field 'p["EnvironmentVariables"]["BACKUP_FILE_PATHS"]')" = $'/synthetic/one & <two>\n/synthetic/three'
check 'settings reach the job environment' test "$(plist_field 'p["EnvironmentVariables"]["BACKUP_KEEP_COPIES"] + p["EnvironmentVariables"]["BACKUP_NAS_FOLDER"] + p["EnvironmentVariables"]["BACKUP_OUTPUT_DIR"]')" = "7/synthetic/nas$T/out"
check 'unset optional settings are absent' test "$(plist_field '"BACKUP_CADDY_CA_FILE" in p["EnvironmentVariables"]')" = False
check 'exactly one job is loaded under the label' test "$(loaded)" = 1
check 'the application-commit warning is shown when BACKUP_APP_REPO is unset' grep -q 'record the application commit as "unknown"' "$T/last.out"
run -- --check
check '--check agrees' test "$STATUS" = 0
check '--check names the commit' grep -q "commit=$C1" "$T/last.out"

# ---- 3. the repository changes or vanishes: the job does not depend on it -------------------------------------
echo '# uncommitted edit' >>"$REPO/scripts/backup/nightly.sh"
check 'an uncommitted edit does not change the installed copy' cmp -s "$REL/nightly.sh" <(git_ show "$C1:scripts/backup/nightly.sh")
mv "$REPO" "$REPO.gone"
RAN=$(env BACKUP_OUTPUT_DIR=/synthetic/out bash "$(plist_field 'p["ProgramArguments"][1]')")
check 'the job still runs with its checkout moved away' test "$RAN" = 'stand-in nightly v1 /synthetic/out'
mv "$REPO.gone" "$REPO"
git_ checkout -q -- scripts/backup/nightly.sh

# ---- 4. replacing a job that is already loaded under the label, from a deleted worktree ----------------------
reset
cat >"$AGENTS/$LABEL.plist" <<'OLD'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict><key>Label</key><string>local.butler.family-alpha-backup</string>
<key>ProgramArguments</key><array><string>/bin/bash</string><string>/synthetic/deleted-worktree/backup.sh</string></array></dict></plist>
OLD
echo "$LABEL" >"$LCTL/loaded"
run --
check 'replace succeeds' test "$STATUS" = 0
check 'still exactly one job under the label' test "$(loaded)" = 1
check 'the old plist was kept, not lost' grep -q 'deleted-worktree' "$INSTALL"/previous-plists/*.plist
check 'the new plist replaced it' test "$(plist_field 'p["ProgramArguments"][1]')" = "$INSTALL/releases/$C1/nightly.sh"
check 'the old job was booted out before the new one was booted in' bash -c 'a=$(grep -n "^bootout" "$1" | head -1 | cut -d: -f1); b=$(grep -n "^bootstrap" "$1" | head -1 | cut -d: -f1); [[ -n "$a" && -n "$b" && "$a" -lt "$b" ]]' _ "$LCTL/calls"
check 'only one plist file is in the LaunchAgents folder' test "$(ls "$AGENTS" | wc -l | tr -d ' ')" = 1

# ---- 5. reinstall (same commit) and a newer commit --------------------------------------------------------------
run --
check 'reinstall of the same commit succeeds' test "$STATUS" = 0
check 'still one job after reinstall' test "$(loaded)" = 1
printf '#!/usr/bin/env bash\necho "stand-in nightly v2 $BACKUP_OUTPUT_DIR"\n' >"$REPO/scripts/backup/nightly.sh"
git_ commit -q -am two
C2=$(git_ rev-parse HEAD)
run --
check 'a newer commit installs' test "$STATUS" = 0
check 'the job now runs the newer copy' test "$(plist_field 'p["ProgramArguments"][1]')" = "$INSTALL/releases/$C2/nightly.sh"
check 'the older recorded copy is kept for rollback' test -f "$INSTALL/releases/$C1/nightly.sh"
check 'still one job after the update' test "$(loaded)" = 1
run -- --commit "$C1"
check 'an older commit can be reinstalled by name' test "$STATUS" = 0
check 'the job runs the older copy again' test "$(plist_field 'p["ProgramArguments"][1]')" = "$INSTALL/releases/$C1/nightly.sh"
chmod 600 "$INSTALL/releases/$C1/nightly.sh"
echo 'tampered' >>"$INSTALL/releases/$C1/nightly.sh"
run -- --commit "$C1"
check 'a different file already recorded for a commit is never overwritten' test "$STATUS" = 2
run -- --check
check '--check reports the tampered copy' test "$STATUS" = 1

# ---- 6. refusals write nothing ----------------------------------------------------------------------------------
refuses() { # description, then run-args; asserts exit 2 and nothing written
  local d=$1
  shift
  reset
  run "$@"
  check "refused: $d" test "$STATUS" = 2
  check "nothing written after: $d" nothing_written
}
printf 'AGE-SECRET-KEY-1SYNTHETICSYNTHETICSYNTHETICSYNTHETICSYNTHETICSYNTHETIC00\n' >"$T/private.txt"
refuses 'recipient file holds a private key' BACKUP_AGE_RECIPIENT_FILE="$T/private.txt" --
check 'the private-key refusal does not print the key' bash -c '! grep -q SYNTHETICSYNTHETIC "$1" "$2"' _ "$T/last.out" "$T/last.err"
echo 'not a recipient' >"$T/norecipient.txt"
refuses 'recipient file without a recipient' BACKUP_AGE_RECIPIENT_FILE="$T/norecipient.txt" --
refuses 'missing recipient file' BACKUP_AGE_RECIPIENT_FILE="$T/none.txt" --
refuses 'relative output folder' BACKUP_OUTPUT_DIR=relative/out --
refuses 'empty output folder' BACKUP_OUTPUT_DIR= --
refuses 'bad retention' BACKUP_KEEP_COPIES=0 --
refuses 'relative NAS folder' BACKUP_NAS_FOLDER=nas --
refuses 'relative file path' BACKUP_FILE_PATHS=$'/ok\nrelative' --
refuses 'docker missing from the job PATH' BACKUP_INSTALL_JOB_PATH="$T/empty-bin" --
refuses 'unknown commit' -- --commit 0000000000000000000000000000000000000000
refuses 'unknown argument' -- --frobnicate
reset
printf '<plist><dict><key>Label</key><string>local.example.other-backup</string><key>ProgramArguments</key><array><string>/x/nightly.sh</string></array></dict></plist>\n' >"$AGENTS/local.example.other-backup.plist"
run --
check 'refused: another LaunchAgent file already schedules a backup' test "$STATUS" = 2
check 'nothing installed after that refusal' test ! -e "$INSTALL"
mkdir -p "$T/repo-home/inside"
git -C "$T/repo-home" init -q
refuses 'install folder inside a git repository' BACKUP_INSTALL_DIR="$T/repo-home/inside/install" --
check 'no folder created inside that repository' test ! -e "$T/repo-home/inside/install"

# ---- 7. launchd step fails: previous plist restored -------------------------------------------------------------
reset
run --
PREV_PLIST_SHA=$(shasum -a 256 "$AGENTS/$LABEL.plist" | cut -d' ' -f1)
printf '#!/usr/bin/env bash\necho "stand-in nightly v3"\n' >"$REPO/scripts/backup/nightly.sh"
git_ commit -q -am three
touch "$LCTL/fail_bootstrap"
run --
check 'a failed bootstrap exits 1' test "$STATUS" = 1
check 'the previous plist is back in place' test "$(shasum -a 256 "$AGENTS/$LABEL.plist" | cut -d' ' -f1)" = "$PREV_PLIST_SHA"
rm -f "$LCTL/fail_bootstrap"

# ---- 7b. a file step fails halfway (disk full, permissions) ----------------------------------------------------
# Shims for cp and mv that fail on request, ahead of the real ones on the installer's own PATH.
FAILBIN="$T/failbin"
mkdir -p "$FAILBIN"
cat >"$FAILBIN/cp" <<'FAKECP'
#!/bin/sh
if [ -f "$LCTL/fail_stage_cp" ]; then
  case "$*" in *.plist.new) echo 'cp: No space left on device' >&2; exit 1 ;; esac
fi
exec /bin/cp "$@"
FAKECP
cat >"$FAILBIN/mv" <<'FAKEMV'
#!/bin/sh
if [ -f "$LCTL/fail_move_new" ]; then
  case "$1" in *.plist.new) echo 'mv: Permission denied' >&2; exit 1 ;; esac
fi
exec /bin/mv "$@"
FAKEMV
chmod +x "$FAILBIN/cp" "$FAILBIN/mv"
fresh_old() { # install the current commit, then commit a change so the next install is a real replacement
  reset
  run --
  OLD_SHA=$(shasum -a 256 "$AGENTS/$LABEL.plist" | cut -d' ' -f1)
  printf '#!/usr/bin/env bash\necho "stand-in %s"\n' "$RANDOM" >"$REPO/scripts/backup/nightly.sh"
  git_ commit -q -am next
  : >"$LCTL/calls" # forget the first install's launchctl calls
}
plist_sha() { shasum -a 256 "$AGENTS/$LABEL.plist" | cut -d' ' -f1; }

fresh_old
touch "$LCTL/fail_stage_cp"
run PATH="$FAILBIN:$PATH" --
rm -f "$LCTL/fail_stage_cp"
check 'staging failure before bootout exits non-zero' test "$STATUS" != 0
check 'staging failure: the old job is still loaded' test "$(loaded)" = 1
check 'staging failure: launchctl was never asked to boot anything out' bash -c '! grep -q "^bootout" "$1"' _ "$LCTL/calls"
check 'staging failure: the old plist is unchanged' test "$(plist_sha)" = "$OLD_SHA"
check 'staging failure: the message says the old job is still loaded' grep -q 'still loaded' "$T/last.err"

fresh_old
touch "$LCTL/fail_move_new"
run PATH="$FAILBIN:$PATH" --
rm -f "$LCTL/fail_move_new"
check 'move failure after bootout exits 1' test "$STATUS" = 1
check 'move failure: the previous plist is back' test "$(plist_sha)" = "$OLD_SHA"
check 'move failure: the previous job is loaded again' test "$(loaded)" = 1
check 'move failure: the message says it was loaded again' grep -q 'loaded again' "$T/last.err"
check 'move failure: no stray staging file' test "$(ls "$AGENTS" | wc -l | tr -d ' ')" = 1

fresh_old
# the move fails, and the reload of the previous plist fails too
touch "$LCTL/fail_move_new" "$LCTL/fail_bootstrap"
run PATH="$FAILBIN:$PATH" --
rm -f "$LCTL/fail_move_new" "$LCTL/fail_bootstrap"
check 'move and reload both failing exits 1' test "$STATUS" = 1
check 'both failing: nothing is loaded' test "$(loaded)" = 0
check 'both failing: the message says NO NIGHTLY BACKUP IS LOADED' grep -q 'NO NIGHTLY BACKUP IS LOADED' "$T/last.err"
check 'both failing: the message prints the exact load command' grep -q "launchctl bootstrap .* $AGENTS/$LABEL.plist" "$T/last.err"

fresh_old
touch "$LCTL/fail_bootstrap"
run --
rm -f "$LCTL/fail_bootstrap"
check 'bootstrap and reload both failing exits 1 and says NO NIGHTLY BACKUP IS LOADED' bash -c 'test "$1" = 1 && grep -q "NO NIGHTLY BACKUP IS LOADED" "$2"' _ "$STATUS" "$T/last.err"

# ---- 8. --no-load and a duplicate job ---------------------------------------------------------------------------
reset
run -- --no-load
check '--no-load succeeds' test "$STATUS" = 0
check '--no-load wrote the plist' test -f "$AGENTS/$LABEL.plist"
check '--no-load made no launchctl call' test ! -s "$LCTL/calls"
reset
run --
printf '%s\n%s\n' "$LABEL" "$LABEL" >"$LCTL/loaded"
run -- --check
check '--check fails when two jobs carry the label' test "$STATUS" = 1

# ---- 9. text checks ---------------------------------------------------------------------------------------------
check 'the installer names no family folder and no checkout path' bash -c '! grep -n -e butler-family-alpha/ -e Developer/local-assistant-core -e /Users/ "$1" "$2"' _ \
  "$ROOT/scripts/backup/install-launchd.sh" "$ROOT/infra/launchd/$LABEL.plist.tmpl"
check 'the template hardcodes no label and no script path' test "$(grep -c -e '<string>local' -e '/nightly.sh</string>' "$ROOT/infra/launchd/$LABEL.plist.tmpl")" = 0

echo "passed: $PASS, failed: $FAILED"
[[ "$FAILED" == 0 ]] || exit 1
