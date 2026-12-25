#!/usr/bin/env bash
# Restore drill for a backup made by scripts/backup/nightly.sh (spec 125, WPC-5): prove that ONE finished backup folder
# restores, by restoring it into a throwaway PostgreSQL container that has no network and is removed at the end.
#
# Usage: restore-drill.sh --backup <butler-backup-... folder> --identity <age identity file> [--report <file>]
#   --backup    a finished folder (local or the NAS copy)
#   --identity  the PRIVATE age key file that matches the backup's recipient. It is only passed to `age -d`; it is never
#               copied, printed or put in the report. Keep it off the Mac mini (docs/BACKUP_RESTORE.md): run the drill
#               on the machine that holds it, or bring the backup folder to that machine.
#   --report    write the JSON report to this new file (mode 0600) instead of standard output
# Environment (all optional):
#   DRILL_POSTGRES_IMAGE     image of the throwaway server (default postgres:17: use the server's major version)
#   DRILL_COMPARE_PROJECT    compose project of a RUNNING stack whose database is compared with the restore
#   DRILL_COMPARE_TABLES     comma-separated schema.table names to compare (default: every user table). A live system
#                            keeps changing, so for a real database name the tables that are stable
#   DRILL_ROLES              comma-separated names of the roles the dump's policies refer to (default butler,butler_runtime).
#                            They are created in the throwaway server (NOLOGIN, no password, no privileges) so pg_restore
#                            can restore the row-level-security policies; set it if the database's role names differ
#   DRILL_HASH_MAX_ROWS      tables with more rows than this are compared by row count only (default 200000)
#
# Steps, in order (each timed in the report): 1 files of the backup re-hash as listed, 2 the dump decrypts and
# `pg_restore --list` reads it, 3 the file archive decrypts and `tar -t` reads it, 4 a throwaway container starts and the
# dump is restored into it, 5 the restored migration revision equals the manifest's, 6 per-table row counts and content
# hashes are taken and, if asked, compared with the live stack, 7 the number of still-unrevoked platform sessions in the
# restore is counted.
#
# What this does NOT do: it does not start the application, API or any worker against the restored database; it does not
# run the session quarantine (docs/RESTORED_SESSION_QUARANTINE.md): a drill database is discarded, a real recovery needs
# that step before anything is started; it does not restore owners or grants (--no-owner --no-acl) and creates only empty, login-less stand-ins for the roles named by DRILL_ROLES; it does not
# restore the archived files to disk; it does not touch the live stack. Plaintext is never written to disk: the dump and
# the archive are decrypted into pipes. The report holds no row content, no path outside the backup folder's own name, no key.
#
# Exit codes: 0 passed, 1 unexpected, 2 configuration or tool missing, 3 the backup files do not verify or decrypt,
# 4 the restore failed (any pg_restore error fails the drill; only error counts per SQLSTATE and missing role names are printed) or restored another revision, 5 the restored data differs from the compared live database.
# Bash 3.2 compatible.
set -euo pipefail
umask 077

BACKUP=""
IDENTITY=""
REPORT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --backup) [[ $# -ge 2 ]] || { echo 'drill: --backup needs a value' >&2; exit 2; }; BACKUP=$2; shift ;;
    --identity) [[ $# -ge 2 ]] || { echo 'drill: --identity needs a value' >&2; exit 2; }; IDENTITY=$2; shift ;;
    --report) [[ $# -ge 2 ]] || { echo 'drill: --report needs a value' >&2; exit 2; }; REPORT=$2; shift ;;
    *) echo "drill: unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done
IMAGE=${DRILL_POSTGRES_IMAGE:-postgres:17}
COMPARE_PROJECT=${DRILL_COMPARE_PROJECT:-}
COMPARE_TABLES=${DRILL_COMPARE_TABLES:-}
HASH_MAX=${DRILL_HASH_MAX_ROWS:-200000}
ROLES=${DRILL_ROLES:-butler,butler_runtime}
RESTORE_DB=butler_drill
NAME="butler-restore-drill-$(date -u +%Y%m%dT%H%M%S)-$$"
WORK=""
CONTAINER=""
FAILED_STEP=""
STARTED_UTC=$(date -u +%Y-%m-%dT%H:%M:%SZ)
T0=$(date +%s)

log() { printf '%s drill: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }
die() { # code message
  local code=$1
  shift
  log "FAILED: $*"
  exit "$code"
}

[[ -n "$BACKUP" && -d "$BACKUP" ]] || die 2 '--backup must be an existing backup folder'
[[ -n "$IDENTITY" && -f "$IDENTITY" && -r "$IDENTITY" ]] || die 2 '--identity must be a readable age identity file'
BACKUP=$(cd "$BACKUP" && pwd -P)
IDENTITY=$(cd "$(dirname "$IDENTITY")" && pwd -P)/$(basename "$IDENTITY")
case "$IDENTITY" in "$BACKUP"/*) die 2 'the identity file must not be kept inside the backup folder' ;; esac
grep -q 'AGE-SECRET-KEY-' "$IDENTITY" || die 2 'the identity file holds no age private key'
[[ -f "$BACKUP/manifest.json" && -f "$BACKUP/SHA256SUMS" && -f "$BACKUP/db.dump.age" ]] || die 2 'the backup folder lacks manifest.json, SHA256SUMS or db.dump.age'
[[ "$HASH_MAX" =~ ^[0-9]+$ ]] || die 2 'DRILL_HASH_MAX_ROWS must be a whole number'
if [[ -n "$COMPARE_TABLES" ]]; then
  [[ "$COMPARE_TABLES" =~ ^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*(,[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*)*$ ]] || die 2 'DRILL_COMPARE_TABLES must be comma-separated schema.table names (lower case, digits, underscore)'
fi
[[ "$ROLES" =~ ^[a-z_][a-z0-9_]{0,62}(,[a-z_][a-z0-9_]{0,62})*$ && ",$ROLES," != *,postgres,* && ",$ROLES," != *,pg_* ]] || die 2 'DRILL_ROLES must be comma-separated plain role names (lower case, digits, underscore; not postgres, not pg_*)'
[[ -z "$COMPARE_TABLES" || -n "$COMPARE_PROJECT" ]] || die 2 'DRILL_COMPARE_TABLES needs DRILL_COMPARE_PROJECT'
for tool in age docker python3 shasum tar; do command -v "$tool" >/dev/null || die 2 "$tool is required"; done
if [[ -n "$REPORT" ]]; then
  [[ ! -e "$REPORT" && -d "$(dirname "$REPORT")" ]] || die 2 '--report must name a new file in an existing folder'
fi

WORK=$(mktemp -d)
STEPS="$WORK/steps.tsv"
: >"$STEPS"

report() { # result
  RESULT=$1 STARTED=$STARTED_UTC FINISHED=$(date -u +%Y-%m-%dT%H:%M:%SZ) ELAPSED=$(($(date +%s) - T0)) FAILED_STEP=$FAILED_STEP \
    BACKUP_NAME=$(basename "$BACKUP") IMAGE=$IMAGE COMPARE_PROJECT=${COMPARE_PROJECT:+requested} WORK=$WORK \
    python3 -I -c 'import json, os
e = os.environ
w = e["WORK"]
def read(name):
    try:
        return json.load(open(w + "/" + name))
    except (OSError, ValueError):
        return None
steps = []
try:
    for line in open(w + "/steps.tsv"):
        n, s, st = line.rstrip("\n").split("\t")
        steps.append({"step": n, "seconds": int(s), "status": st})
except OSError:
    pass
out = {
    "format": 1,
    "result": e["RESULT"],
    "failed_step": e["FAILED_STEP"] or None,
    "started_utc": e["STARTED"],
    "finished_utc": e["FINISHED"],
    "elapsed_seconds": int(e["ELAPSED"]),
    "backup_folder": e["BACKUP_NAME"],
    "server_image": e["IMAGE"],
    "steps": steps,
    "facts": read("facts.json"),
    "comparison": read("comparison.json") or {"status": "not_requested" if not e["COMPARE_PROJECT"] else "not_reached"},
    "quarantine": "not_done",
    "note": "Restored only into a throwaway container with no network, now removed. No application, API or worker was started against it. The session quarantine was not run. Owners, grants and roles were not restored.",
}
print(json.dumps(out, indent=2, sort_keys=True))' || true
}

cleanup() {
  local status=$?
  trap - EXIT
  set +e
  if [[ -n "$CONTAINER" ]]; then docker rm -f -v "$CONTAINER" >/dev/null 2>&1; fi
  if [[ -n "$WORK" && -d "$WORK" ]]; then
    local result=passed
    [[ "$status" == 0 ]] || result=failed
    if [[ -n "$REPORT" ]]; then report "$result" >"$REPORT"; chmod 600 "$REPORT" 2>/dev/null; else report "$result"; fi
    rm -rf "$WORK"
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'FAILED_STEP=${FAILED_STEP:-interrupted}; exit 130' INT TERM HUP

STEP_START=0
begin() { FAILED_STEP=$1; STEP_START=$(date +%s); log "step: $1"; }
finish() { printf '%s\t%s\t%s\n' "$FAILED_STEP" "$(($(date +%s) - STEP_START))" ok >>"$STEPS"; FAILED_STEP=""; }
dsql() { # run SQL in the drill container
  docker exec -e PGOPTIONS='-c timezone=UTC -c datestyle=ISO,MDY -c extra_float_digits=3 -c intervalstyle=postgres -c bytea_output=hex' \
    "$CONTAINER" psql -U postgres -d "$RESTORE_DB" -At -F "$(printf '\t')" -v ON_ERROR_STOP=1 -c "$1"
}

# ---- 1. the files of the backup re-hash as listed (manifest and checksum file) -------------------------------------
begin verify_files
python3 -I - "$BACKUP" >"$WORK/facts-files.json" <<'PY' || die 3 'the manifest is unreadable, or a listed file is missing or does not match its recorded SHA-256'
import hashlib, json, os, sys
d = sys.argv[1]
m = json.load(open(d + "/manifest.json"))
assert m["format"] == 1 and m["files"], "format"
names = [f["name"] for f in m["files"]]
assert "db.dump.age" in names, "no dump listed"
for f in m["files"]:
    assert "/" not in f["name"] and not f["name"].startswith("."), "odd name"
    data = open(os.path.join(d, f["name"]), "rb").read()
    assert len(data) == f["bytes"], "size"
    assert hashlib.sha256(data).hexdigest() == f["sha256"], "hash"
print(json.dumps({"files": names, "revision": m["database"]["migration_live"], "created_utc": m["created_utc"],
                  "application_commit": m["application"]["commit"], "caddy_ca_included": m["caddy_ca_included"]}))
PY
(cd "$BACKUP" && shasum -a 256 -c SHA256SUMS >/dev/null 2>&1) || die 3 'SHA256SUMS does not verify'
MANIFEST_REVISION=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["revision"])' "$WORK/facts-files.json")
HAS_FILES=$(python3 -I -c 'import json,sys; print("yes" if "files.tar.age" in json.load(open(sys.argv[1]))["files"] else "no")' "$WORK/facts-files.json")
finish

# ---- 2. the dump decrypts with this identity and pg_restore can read its table of contents -------------------------
begin start_container
CONTAINER=$(docker run -d --name "$NAME" --network none --label butler.restore-drill=1 -e POSTGRES_HOST_AUTH_METHOD=trust \
  -e POSTGRES_USER=postgres "$IMAGE" -c log_error_verbosity=verbose) || die 4 "could not start the throwaway server from $IMAGE (is the image present?)"
CONTAINER=$NAME
ready=""
for _ in $(seq 1 90); do
  if docker exec "$CONTAINER" pg_isready -h 127.0.0.1 -U postgres -q >/dev/null 2>&1; then ready=yes; break; fi
  sleep 1
done
[[ -n "$ready" ]] || die 4 'the throwaway server did not become ready'
docker exec "$CONTAINER" createdb -U postgres "$RESTORE_DB" || die 4 'could not create the drill database'
# The dump's row-level-security policies are "TO <role>": without these roles pg_restore fails. They are empty stand-ins.
IFS=, read -r -a ROLE_LIST <<<"$ROLES"
for role in "${ROLE_LIST[@]}"; do
  docker exec "$CONTAINER" psql -U postgres -d "$RESTORE_DB" -v ON_ERROR_STOP=1 -q -c "create role \"$role\" nologin" >/dev/null ||
    die 4 "could not create the stand-in role $role in the throwaway server"
done
finish

begin verify_dump
age -d -i "$IDENTITY" "$BACKUP/db.dump.age" 2>"$WORK/age.err" | docker exec -i "$CONTAINER" pg_restore --list >"$WORK/db.list" 2>"$WORK/list.err" ||
  die 3 'the dump does not decrypt with this identity, or pg_restore --list cannot read it'
DUMP_ENTRIES=$(grep -vc '^;' "$WORK/db.list" || true)
[[ "$DUMP_ENTRIES" -gt 0 ]] && grep -q 'alembic_version' "$WORK/db.list" || die 3 'the decrypted dump lists no entries or no alembic_version table'
finish

# ---- 3. the file archive decrypts and reads back (listing only: nothing is extracted) ------------------------------
TAR_ENTRIES=0
if [[ "$HAS_FILES" == yes ]]; then
  begin verify_archive
  age -d -i "$IDENTITY" "$BACKUP/files.tar.age" 2>>"$WORK/age.err" | tar -tf - >"$WORK/tar.list" 2>/dev/null || die 3 'the file archive does not decrypt with this identity or cannot be read'
  TAR_ENTRIES=$(grep -c . "$WORK/tar.list" || true)
  [[ "$TAR_ENTRIES" -gt 0 ]] || die 3 'the file archive is empty'
  finish
fi

# ---- 4. restore into the throwaway server ----------------------------------------------------------------------------
begin restore
if ! age -d -i "$IDENTITY" "$BACKUP/db.dump.age" 2>>"$WORK/age.err" |
  docker exec -i "$CONTAINER" pg_restore -U postgres -d "$RESTORE_DB" --no-owner --no-acl >"$WORK/restore.out" 2>"$WORK/restore.err"; then
  # The server's messages can quote data, so they are never printed. The server log (verbose, so each line carries its
  # SQLSTATE) is reduced to a count per SQLSTATE; roles are named only when they match a plain identifier.
  codes=$(docker logs "$CONTAINER" 2>&1 | sed -n 's/.*ERROR:  \([0-9A-Z]\{5\}\): .*/\1/p' | sort | uniq -c | awk '{printf "%s%s x%s", sep, $2, $1; sep=", "}') || codes=""
  missing=$(sed -n 's/.*role "\([a-z_][a-z0-9_]*\)" does not exist.*/\1/p' "$WORK/restore.err" | sort -u | head -5 | tr '\n' ' ') || missing=""
  msg="pg_restore reported problems; errors by SQLSTATE: ${codes:-none read from the server log}"
  [[ -z "$missing" ]] || msg="$msg; missing role(s): ${missing% } (name them in DRILL_ROLES)"
  die 4 "$msg (messages are not printed because they can quote data)"
fi
finish

# ---- 5. the restored migration revision is the one the manifest recorded -------------------------------------------
begin check_revision
RESTORED_REVISION=$(dsql 'select version_num from alembic_version') || die 4 'the restored database has no readable alembic_version'
[[ "$RESTORED_REVISION" == "$MANIFEST_REVISION" ]] || die 4 "the restore holds revision $RESTORED_REVISION, the manifest says $MANIFEST_REVISION"
finish

# ---- 6. row counts and content hashes; compare with a live stack if asked --------------------------------------------
INVENTORY_SQL() { # $1 = extra WHERE (may be empty)
  cat <<SQL
select t.schemaname || '.' || t.tablename, c.n,
  case when c.n <= $HASH_MAX then (xpath('/row/h/text()', query_to_xml(format('select md5(coalesce(string_agg(rr_::text, %L order by rr_::text), %L)) as h from %I.%I rr_','|', '', t.schemaname, t.tablename), false, true, '')))[1]::text else '-' end
from pg_tables t,
  lateral (select (xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', t.schemaname, t.tablename), false, true, '')))[1]::text::bigint as n) c
where t.schemaname not in ('pg_catalog', 'information_schema') $1
order by 1
SQL
}
FILTER=""
if [[ -n "$COMPARE_TABLES" ]]; then
  quoted=$(printf '%s' "$COMPARE_TABLES" | sed "s/,/','/g")
  FILTER="and t.schemaname || '.' || t.tablename in ('$quoted')"
fi
begin inventory
dsql "$(INVENTORY_SQL "$FILTER")" >"$WORK/restored.tsv" || die 4 'could not take the table inventory of the restored database'
[[ -s "$WORK/restored.tsv" ]] || die 4 'the restored database holds no tables to inventory'
finish

if [[ -n "$COMPARE_PROJECT" ]]; then
  begin compare
  SRC=$(docker ps --filter "label=com.docker.compose.project=$COMPARE_PROJECT" --filter label=com.docker.compose.service=postgres --filter status=running --format '{{.ID}}')
  [[ -n "$SRC" && "$SRC" != *$'\n'* ]] || die 2 "expected exactly one running postgres container in project $COMPARE_PROJECT"
  SRC_USER=$(docker exec "$SRC" printenv POSTGRES_USER)
  SRC_DB=$(docker exec "$SRC" printenv POSTGRES_DB)
  docker exec -e PGOPTIONS='-c timezone=UTC -c datestyle=ISO,MDY -c extra_float_digits=3 -c intervalstyle=postgres -c bytea_output=hex' \
    "$SRC" psql -U "$SRC_USER" -d "$SRC_DB" -At -F "$(printf '\t')" -v ON_ERROR_STOP=1 -c "$(INVENTORY_SQL "$FILTER")" >"$WORK/source.tsv" ||
    die 2 'could not take the table inventory of the live database'
  python3 -I - "$WORK/source.tsv" "$WORK/restored.tsv" >"$WORK/comparison.json" <<'PY'
import json, sys

def load(path):
    out = {}
    for line in open(path):
        name, n, h = line.rstrip("\n").split("\t")
        out[name] = (int(n), h)
    return out

src, res = load(sys.argv[1]), load(sys.argv[2])
only_src = sorted(set(src) - set(res))
only_res = sorted(set(res) - set(src))
count_diff = sorted(t for t in src if t in res and src[t][0] != res[t][0])
hash_diff = sorted(t for t in src if t in res and src[t][0] == res[t][0] and "-" not in (src[t][1], res[t][1]) and src[t][1] != res[t][1])
count_only = sorted(t for t in src if t in res and "-" in (src[t][1], res[t][1]))
same = not (only_src or only_res or count_diff or hash_diff)
print(json.dumps({"status": "identical" if same else "differs", "tables_compared": len(set(src) & set(res)),
                  "tables_only_in_live": only_src, "tables_only_in_restore": only_res,
                  "row_count_differs": count_diff, "content_hash_differs": hash_diff,
                  "compared_by_row_count_only": count_only}, sort_keys=True))
PY
  finish
fi

# ---- 7. facts for the report (no row content) ----------------------------------------------------------------------
begin collect_facts
UNREVOKED=$(dsql 'select count(*) from public.auth_sessions where revoked_at is null' 2>/dev/null || echo unknown)
[[ "$UNREVOKED" =~ ^[0-9]+$ ]] || UNREVOKED=unknown
FACTS_FILES="$WORK/facts-files.json" DUMP_ENTRIES=$DUMP_ENTRIES TAR_ENTRIES=$TAR_ENTRIES RESTORED_REVISION=$RESTORED_REVISION UNREVOKED=$UNREVOKED \
  INVENTORY="$WORK/restored.tsv" python3 -I -c 'import json, os
e = os.environ
f = json.load(open(e["FACTS_FILES"]))
rows = [l.rstrip("\n").split("\t") for l in open(e["INVENTORY"])]
facts = {
    "backup_created_utc": f["created_utc"],
    "application_commit_in_manifest": f["application_commit"],
    "files_verified": f["files"],
    "dump_toc_entries": int(e["DUMP_ENTRIES"]),
    "file_archive_entries": int(e["TAR_ENTRIES"]),
    "caddy_ca_included_in_manifest": f["caddy_ca_included"],
    "restored_revision": e["RESTORED_REVISION"],
    "restored_tables": len(rows),
    "restored_rows_total": sum(int(r[1]) for r in rows),
    "unrevoked_platform_sessions_in_restore": e["UNREVOKED"] if e["UNREVOKED"] == "unknown" else int(e["UNREVOKED"]),
}
print(json.dumps(facts, sort_keys=True))' >"$WORK/facts.json"
finish

if [[ -n "$COMPARE_PROJECT" ]]; then
  [[ "$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["status"])' "$WORK/comparison.json")" == identical ]] || {
    FAILED_STEP=compare
    die 5 'the restored data differs from the live database (see the report for the table names)'
  }
fi
log "passed: the backup restored into a throwaway server and was removed (quarantine NOT done: nothing was started against it)"
