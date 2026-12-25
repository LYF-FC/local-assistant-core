#!/usr/bin/env bash
# Install (or replace) the ONE nightly backup LaunchAgent on this Mac (spec 125, WPC-4). The OWNER runs this; nothing
# in the repository or its tests runs it against a real launchd.
#
# What it does:
#   1. copies scripts/backup/nightly.sh AS COMMITTED at one commit into a fixed folder
#      (<install dir>/releases/<full commit>/), records the commit and the file's SHA-256 beside it, and points the
#      job at that copy. The job therefore does not depend on any checkout or worktree that may change or vanish;
#   2. renders infra/launchd/local.butler.family-alpha-backup.plist.tmpl with the settings given as environment
#      variables, keeping the previous plist in <install dir>/previous-plists/;
#   3. boots the existing job out BY LABEL, puts the new plist in place under the SAME label and boots it in, then
#      checks that exactly one job with that label is loaded.
# It never runs the backup, never opens a key (a recipient file that holds a private key is refused), never touches
# the old uncommitted backup.sh, a database, a container or any file outside the install dir and the LaunchAgents
# folder. Retiring the old script is a separate owner step after the first verified run (docs/BACKUP_RESTORE.md).
#
# Usage: install-launchd.sh [--commit REV] [--dry-run] [--no-load] [--check]
#   --commit REV  commit to install (default: HEAD of the repository this script is in)
#   --dry-run     validate and print the plan; write nothing, call no launchctl
#   --no-load     write the copy and the plist but do not boot the job in or out
#   --check       read-only: report the installed commit and whether the plist, the copy and the loaded job agree
# Settings (environment): BACKUP_OUTPUT_DIR and BACKUP_AGE_RECIPIENT_FILE are required; optional BACKUP_COMPOSE_PROJECT,
# BACKUP_FILE_PATHS, BACKUP_NAS_FOLDER, BACKUP_CADDY_CA_FILE, BACKUP_KEEP_COPIES, BACKUP_APP_REPO (see nightly.sh).
# Test and relocation knobs: BACKUP_INSTALL_DIR, BACKUP_LAUNCHD_DIR, BACKUP_INSTALL_LAUNCHCTL, BACKUP_INSTALL_JOB_PATH.
#
# Exit codes: 0 done, 1 launchd step failed or --check found a difference, 2 refused (configuration or checks).
# Bash 3.2 compatible (macOS system bash).
set -euo pipefail
umask 077

LABEL=local.butler.family-alpha-backup
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)
TEMPLATE="$ROOT/infra/launchd/$LABEL.plist.tmpl"
SOURCE_PATH=scripts/backup/nightly.sh
INSTALL_DIR=${BACKUP_INSTALL_DIR:-$HOME/.local/share/butler-backup}
LAUNCHD_DIR=${BACKUP_LAUNCHD_DIR:-$HOME/Library/LaunchAgents}
LAUNCHCTL=${BACKUP_INSTALL_LAUNCHCTL:-launchctl}
JOB_PATH=${BACKUP_INSTALL_JOB_PATH:-/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin}
DOMAIN="gui/$(id -u)"
PLIST="$LAUNCHD_DIR/$LABEL.plist"
SETTINGS="BACKUP_OUTPUT_DIR BACKUP_AGE_RECIPIENT_FILE BACKUP_COMPOSE_PROJECT BACKUP_FILE_PATHS BACKUP_NAS_FOLDER BACKUP_CADDY_CA_FILE BACKUP_KEEP_COPIES BACKUP_APP_REPO"

COMMIT_ARG=HEAD
DRY=""
NO_LOAD=""
CHECK=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --commit)
      [[ $# -ge 2 ]] || { echo 'install: --commit needs a value' >&2; exit 2; }
      COMMIT_ARG=$2
      shift
      ;;
    --dry-run) DRY=1 ;;
    --no-load) NO_LOAD=1 ;;
    --check) CHECK=1 ;;
    *) echo "install: unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done

die() { echo "install: $*" >&2; exit 2; }
say() { echo "install: $*"; }
sha256() { shasum -a 256 "$1" | cut -d' ' -f1; }

[[ "$INSTALL_DIR" == /* && "$LAUNCHD_DIR" == /* ]] || die 'the install and LaunchAgents folders must be absolute paths'
[[ -f "$TEMPLATE" ]] || die 'the plist template is missing from the repository'

loaded_count() { # number of loaded jobs with the label, from `launchctl list` (columns: pid status label)
  "$LAUNCHCTL" list | awk -v l="$LABEL" '$3 == l { n++ } END { print n + 0 }'
}

# ---- --check: read-only ----------------------------------------------------------------------------------------
if [[ -n "$CHECK" ]]; then
  [[ -f "$PLIST" ]] || { echo "check: FAIL no plist for $LABEL in the LaunchAgents folder" >&2; exit 1; }
  prog=$(python3 -I - "$PLIST" "$LABEL" <<'PY'
import plistlib, sys
p = plistlib.load(open(sys.argv[1], "rb"))
assert p["Label"] == sys.argv[2], "label differs"
print(p["ProgramArguments"][1])
PY
  ) || { echo 'check: FAIL the plist is unreadable or has another label' >&2; exit 1; }
  case "$prog" in
    "$INSTALL_DIR"/releases/*/nightly.sh) ;;
    *) echo 'check: FAIL the job does not run a copy under the install folder' >&2; exit 1 ;;
  esac
  rel=$(dirname "$prog")
  commit=$(basename "$rel")
  [[ -f "$prog" && -f "$rel/INSTALLED" ]] || { echo 'check: FAIL the installed copy or its record is missing' >&2; exit 1; }
  recorded=$(sed -n 's/^sha256=//p' "$rel/INSTALLED")
  [[ "$recorded" == "$(sha256 "$prog")" ]] || { echo 'check: FAIL the installed copy no longer matches its recorded SHA-256' >&2; exit 1; }
  n=$(loaded_count)
  [[ "$n" == 1 ]] || { echo "check: FAIL $n loaded jobs with the label (expected exactly 1)" >&2; exit 1; }
  echo "check: ok commit=$commit sha256=$recorded loaded_jobs=1"
  exit 0
fi

# ---- validate the settings (no secret is read) -----------------------------------------------------------------
[[ -n "${BACKUP_OUTPUT_DIR:-}" && "$BACKUP_OUTPUT_DIR" == /* ]] || die 'BACKUP_OUTPUT_DIR must be set to an absolute path'
RECIP=${BACKUP_AGE_RECIPIENT_FILE:-}
[[ -n "$RECIP" && "$RECIP" == /* && -f "$RECIP" && -r "$RECIP" ]] || die 'BACKUP_AGE_RECIPIENT_FILE must be an absolute path to a readable file of PUBLIC age recipients'
if grep -q -e 'AGE-SECRET-KEY' -e 'PRIVATE KEY' "$RECIP" 2>/dev/null; then
  die 'the recipient file holds a private key; give it a file with only the public recipient (age1...)'
fi
grep -q '^age1' "$RECIP" || die 'the recipient file has no public age recipient line (age1...)'
for v in BACKUP_NAS_FOLDER BACKUP_CADDY_CA_FILE BACKUP_APP_REPO; do
  val=${!v:-}
  [[ -z "$val" || "$val" == /* ]] || die "$v must be an absolute path or empty"
done
KEEP_VAL=${BACKUP_KEEP_COPIES:-}
[[ -z "$KEEP_VAL" || "$KEEP_VAL" =~ ^[1-9][0-9]*$ ]] || die 'BACKUP_KEEP_COPIES must be a whole number of at least 1'
for v in $SETTINGS; do
  [[ "$v" == BACKUP_FILE_PATHS ]] && continue
  val=${!v:-}
  [[ "$val" != *$'\n'* ]] || die "$v must be one line"
done
while IFS= read -r line; do
  [[ -z "$line" || "$line" == /* ]] || die 'BACKUP_FILE_PATHS must list absolute paths, one per line'
done <<<"${BACKUP_FILE_PATHS:-}"
for tool in docker age python3; do
  PATH="$JOB_PATH" command -v "$tool" >/dev/null || die "$tool is not on the job's PATH ($JOB_PATH)"
done

# ---- the commit and the exact committed bytes ------------------------------------------------------------------
git -C "$ROOT" rev-parse --git-dir >/dev/null 2>&1 || die 'this script must run from a git checkout (the copy is taken from a commit)'
COMMIT=$(git -C "$ROOT" rev-parse --verify "$COMMIT_ARG^{commit}" 2>/dev/null) || die "cannot resolve commit: $COMMIT_ARG"
[[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || die 'unexpected commit id'
git -C "$ROOT" cat-file -e "$COMMIT:$SOURCE_PATH" 2>/dev/null || die "commit $COMMIT has no $SOURCE_PATH"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
git -C "$ROOT" show "$COMMIT:$SOURCE_PATH" >"$WORK/nightly.sh"
[[ -s "$WORK/nightly.sh" ]] || die 'the committed script is empty'
bash -n "$WORK/nightly.sh" || die 'the committed script does not parse'
SHA=$(sha256 "$WORK/nightly.sh")
if ! git -C "$ROOT" diff --quiet "$COMMIT" -- "$SOURCE_PATH" 2>/dev/null; then
  say "note: the working copy of $SOURCE_PATH differs from commit $COMMIT; the installed copy is the committed one"
fi
# The script defaults the application commit of the manifest to the git folder above it; an install folder inside some
# other repository would make the manifest name that repository. Look at the nearest existing ancestor.
ANCESTOR=$INSTALL_DIR
while [[ ! -d "$ANCESTOR" ]]; do ANCESTOR=$(dirname "$ANCESTOR"); done
if git -C "$ANCESTOR" rev-parse --git-dir >/dev/null 2>&1; then
  die 'the install folder would be inside a git repository; choose another BACKUP_INSTALL_DIR'
fi
REL="$INSTALL_DIR/releases/$COMMIT"
SCRIPT="$REL/nightly.sh"
LOG_DIR="$INSTALL_DIR/logs"
if [[ -e "$SCRIPT" && "$(sha256 "$SCRIPT")" != "$SHA" ]]; then
  die "a different file is already installed for commit $COMMIT; refusing to overwrite a recorded copy"
fi

# ---- never a second schedule: no other LaunchAgent file may run the backup -------------------------------------
if [[ -d "$LAUNCHD_DIR" ]]; then
  for f in "$LAUNCHD_DIR"/*.plist; do
    [[ -e "$f" && "$f" != "$PLIST" ]] || continue
    if grep -q -e 'nightly\.sh' -e 'butler-backup' -e 'backup\.sh' "$f" 2>/dev/null; then
      die "another LaunchAgent file looks like a backup schedule ($(basename "$f")); resolve it by hand first so there is only one"
    fi
  done
fi

# ---- render the plist -------------------------------------------------------------------------------------------
SETTINGS_NAMES=$SETTINGS INSTALL_JOB_PATH=$JOB_PATH python3 -I - "$TEMPLATE" "$WORK/new.plist" "$LABEL" "$SCRIPT" "$LOG_DIR" <<'PY'
import os, plistlib, sys
from xml.sax.saxutils import escape

template, out, label, script, log_dir = sys.argv[1:6]
env = {"PATH": os.environ["INSTALL_JOB_PATH"]}
for name in os.environ["SETTINGS_NAMES"].split():
    if os.environ.get(name):
        env[name] = os.environ[name]
lines = []
for key in sorted(env):
    lines.append("    <key>%s</key>\n    <string>%s</string>" % (escape(key), escape(env[key])))
text = open(template, encoding="utf-8").read()
for token, value in (("@LABEL@", label), ("@SCRIPT@", script), ("@LOG_DIR@", log_dir)):
    text = text.replace(token, escape(value))
text = text.replace("@ENVIRONMENT@", "\n".join(lines))
parsed = plistlib.loads(text.encode("utf-8"))  # must be a valid property list
assert parsed["Label"] == label and parsed["ProgramArguments"][1] == script
assert parsed["EnvironmentVariables"] == env  # round trip: escaping lost nothing
assert parsed["StartCalendarInterval"] == {"Hour": 2, "Minute": 15}
open(out, "w", encoding="utf-8").write(text)
PY
if command -v plutil >/dev/null 2>&1; then plutil -lint "$WORK/new.plist" >/dev/null || die 'plutil rejected the rendered plist'; fi

say "label:           $LABEL (the same label as the job it replaces; 02:15 daily)"
say "commit:          $COMMIT"
say "installed copy:  $SCRIPT"
say "sha256:          $SHA"
say "plist:           $PLIST"
[[ -n "${BACKUP_APP_REPO:-}" ]] || say 'note: BACKUP_APP_REPO is not set; the manifest will record the application commit as "unknown"'
if [[ -n "$DRY" ]]; then
  say 'dry run: nothing was written and launchctl was not called'
  exit 0
fi

# ---- write ------------------------------------------------------------------------------------------------------
mkdir -p -m 700 "$INSTALL_DIR" "$INSTALL_DIR/releases" "$LOG_DIR" "$INSTALL_DIR/previous-plists"
mkdir -p "$LAUNCHD_DIR"
if [[ ! -e "$SCRIPT" ]]; then
  mkdir -p -m 700 "$REL"
  install -m 500 "$WORK/nightly.sh" "$REL/nightly.sh.new"
  mv "$REL/nightly.sh.new" "$SCRIPT"
fi
printf 'commit=%s\nsha256=%s\ninstalled_utc=%s\nsource=%s\n' "$COMMIT" "$SHA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$SOURCE_PATH" >"$REL/INSTALLED"
[[ "$(sha256 "$SCRIPT")" == "$SHA" ]] || die 'the installed copy does not match what was read from the commit'

PREV=""
if [[ -f "$PLIST" ]]; then
  PREV="$INSTALL_DIR/previous-plists/$(date -u +%Y%m%dT%H%M%SZ).plist"
  cp "$PLIST" "$PREV"
  say "previous plist kept: $PREV"
fi

if [[ -n "$NO_LOAD" ]]; then
  cp "$WORK/new.plist" "$PLIST.new"
  mv "$PLIST.new" "$PLIST"
  say "written without loading (--no-load). Load it with: launchctl bootstrap $DOMAIN $PLIST"
  exit 0
fi

# Replace by label. Every file step that can fail (disk full, permissions) happens BEFORE the old job is booted out, so a
# failure there leaves the old job loaded and untouched. After the bootout, any failure restores and reloads the
# previous plist; if that fails too, say loudly that no nightly backup is loaded.
cp "$WORK/new.plist" "$PLIST.new" || { rm -f "$PLIST.new"; die "could not stage the new plist ($PLIST.new); the previous backup job is still loaded and unchanged"; }
RESTORE=""
if [[ -n "$PREV" ]]; then
  RESTORE="$PLIST.restore"
  cp "$PREV" "$RESTORE" || { rm -f "$PLIST.new"; die "could not stage the previous plist for rollback; the previous backup job is still loaded and unchanged"; }
fi
no_job_loaded() {
  {
    echo '################################################################################'
    echo "install: NO NIGHTLY BACKUP IS LOADED. $1"
    echo "install: load one now with: launchctl bootstrap $DOMAIN $PLIST"
    echo '################################################################################'
  } >&2
}
rollback() { # $1 = what failed; restores the previous plist and loads it again
  echo "install: $1; restoring the previous plist" >&2
  rm -f "$PLIST.new"
  if [[ -n "$RESTORE" ]]; then
    if mv "$RESTORE" "$PLIST" && "$LAUNCHCTL" bootstrap "$DOMAIN" "$PLIST"; then
      echo 'install: the previous backup job is loaded again' >&2
    else
      no_job_loaded 'The previous job could not be restored or loaded either.'
    fi
  else
    rm -f "$PLIST"
    no_job_loaded 'There was no previous plist to restore.'
  fi
  exit 1
}
"$LAUNCHCTL" bootout "$DOMAIN/$LABEL" >/dev/null 2>&1 || true
mv "$PLIST.new" "$PLIST" || rollback "moving the new plist into place failed"
"$LAUNCHCTL" bootstrap "$DOMAIN" "$PLIST" || rollback "launchctl bootstrap FAILED"
rm -f "$RESTORE"
n=$(loaded_count)
if [[ "$n" != 1 ]]; then
  echo "install: FAILED: $n loaded jobs with label $LABEL (expected exactly 1)" >&2
  exit 1
fi
say "installed: exactly one loaded job with label $LABEL, running commit $COMMIT"
say 'next: run it once by hand (docs/BACKUP_RESTORE.md), then run the restore drill before retiring the old script'
