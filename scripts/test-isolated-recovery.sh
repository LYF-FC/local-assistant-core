#!/usr/bin/env bash
# Disposable drill for app.restore_isolated: its own per-run Compose projects, servers and volumes, synthetic data.
# Checks that a wrong, live, ambiguous or busy target is refused without a change, that a preview changes nothing,
# that a review does not carry to another server with a copy of the same database, and that apply and its replay are
# exactly once. Run by scripts/test-containers.sh; also runnable alone.
set -euo pipefail
cd "$(dirname "$0")/.."
export BUTLER_ENV=production
export BUTLER_POSTGRES_DB=butler_restore_drill
export BUTLER_POSTGRES_PASSWORD=synthetic-iso-drill-only-password-0123456789
export BUTLER_RUNTIME_PASSWORD=synthetic-iso-runtime-only-password-0123456789
# A name of this run only, so that cleanup can never reach another run's database or an existing project.
RUN=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')
PROJECT="butler-ci-isolated-$RUN"
OTHER_PROJECT="$PROJECT-other"
export COMPOSE_PROJECT_NAME=$PROJECT
export BUTLER_AUTH_ORIGIN=https://localhost:28443
export BUTLER_HTTP_PORT=28080
export BUTLER_HTTPS_PORT=28443
export BUTLER_SPEECH_ENABLED=false
compose() { docker compose -p "$PROJECT" -f infra/core/compose.yml "$@"; }
other() { docker compose -p "$OTHER_PROJECT" -f infra/core/compose.yml "$@"; }
# Refuse before cleanup is registered: whatever already carries these names is not ours to remove.
for name in "$PROJECT" "$OTHER_PROJECT"; do
  for list in 'ps -aq' 'volume ls -q' 'network ls -q'; do
    # shellcheck disable=SC2086
    found=$(docker $list --filter "label=com.docker.compose.project=$name")
    [[ -z "$found" ]] || { echo "Compose project $name already exists; nothing was changed" >&2; exit 1; }
  done
done
WORK=$(mktemp -d)
OTHER_STARTED=false
cleanup() {
  status=$?
  set +e
  if [[ "$status" != 0 ]]; then compose logs --no-color --tail 60 postgres; fi
  jobs -p | xargs -r kill 2>/dev/null
  if [[ "$OTHER_STARTED" == true ]]; then other down --volumes --remove-orphans --rmi local; fi
  compose down --volumes --remove-orphans --rmi local
  rm -rf "$WORK"
  return "$status"
}
trap cleanup EXIT
sql() { compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "${2:-$POSTGRES_DB}" -Atc "$1"' sh "$1" "${2:-}"; }
# Only the database and the one-shot migration container run: no API, worker or reverse proxy.
compose up -d --wait --wait-timeout 120 postgres
compose run --rm -T migrate
SEED=$(compose run --rm -T migrate python - seed < scripts/isolated-recovery-fixtures.py)
OPERATOR=$(jq -r .operator <<<"$SEED")
APPROVAL=$(jq -r .approval <<<"$SEED")
JOB=$(jq -r .job <<<"$SEED")
OID=$(sql "SELECT oid FROM pg_database WHERE datname='$BUTLER_POSTGRES_DB'")
state() { compose run --rm -T migrate python - state < scripts/isolated-recovery-fixtures.py; }
isolated() {
  local kind=$1; shift
  compose run --rm -T migrate python -m app.restore_isolated "$kind" --environment production \
    --restored-database "$BUTLER_POSTGRES_DB" --database-oid "$OID" --live-database butler --operator "$OPERATOR" "$@"
}
expect_refused() { # <exit code> <message> <command...>
  local want=$1 message=$2 code=0 out err
  shift 2
  out=$("$@" 2>"$BUTLER_ERR") || code=$?
  err=$(<"$BUTLER_ERR")
  [[ "$code" == "$want" && -z "$out" && "$err" == *"$message"* ]] || { echo "Expected exit $want with '$message', got $code: $err" >&2; exit 1; }
}
BUTLER_ERR="$WORK/stderr"
BEFORE=$(state)
[[ "$(jq .unrevoked <<<"$BEFORE")" == 1 && "$(jq -r .job <<<"$BEFORE")" == queued ]]

# The existing entry points still refuse a production-class environment, flag by flag.
for module in restore_sessions restore_execution; do
  if compose run --rm -T migrate python -m "app.$module" --environment production --restored-database "$BUTLER_POSTGRES_DB" --operator "$OPERATOR" >/dev/null 2>&1; then
    echo "app.$module accepted a production environment" >&2; exit 1
  fi
done

# Wrong or live targets: refused before a plan exists, with no change.
expect_refused 1 'failed' isolated sessions --environment test
expect_refused 2 'differs' compose run --rm -T migrate python -m app.restore_isolated sessions --environment production \
  --restored-database "$BUTLER_POSTGRES_DB" --database-oid "$((OID + 1))" --live-database butler --operator "$OPERATOR"
expect_refused 1 'failed' compose run --rm -T migrate python -m app.restore_isolated sessions --environment production \
  --restored-database "$BUTLER_POSTGRES_DB" --database-oid "$OID" --live-database "$BUTLER_POSTGRES_DB" --operator "$OPERATOR"
expect_refused 2 'differs' compose run --rm -T -e BUTLER_POSTGRES_DB=butler migrate python -m app.restore_isolated sessions --environment production \
  --restored-database "$BUTLER_POSTGRES_DB" --database-oid "$OID" --live-database butler --operator "$OPERATOR"

# The named live database exists, as the maintenance database or as a template, which the catalog count exempts.
expect_refused 2 'live database exists' isolated sessions --live-database postgres
sql 'CREATE DATABASE butler_template_drill IS_TEMPLATE true' postgres >/dev/null
expect_refused 2 'live database exists' isolated sessions --live-database butler_template_drill
sql 'ALTER DATABASE butler_template_drill IS_TEMPLATE false' postgres >/dev/null
sql 'DROP DATABASE butler_template_drill' postgres >/dev/null

# Ambiguous server: a second database exists.
sql 'CREATE DATABASE butler_second_drill' postgres >/dev/null
expect_refused 2 'another database exists' isolated sessions
sql 'DROP DATABASE butler_second_drill' postgres >/dev/null

# A consumer is still connected to the restored database.
compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT pg_sleep(60)"' >/dev/null 2>&1 &
SLEEPER=$!
for _ in $(seq 1 30); do
  [[ "$(sql "SELECT count(*) FROM pg_stat_activity WHERE datname='$BUTLER_POSTGRES_DB' AND query LIKE '%pg_sleep(60)%' AND pid<>pg_backend_pid()")" -ge 1 ]] && break
  sleep 1
done
expect_refused 2 'Another client is connected to the restored database; stop every consumer' isolated sessions
sql "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='$BUTLER_POSTGRES_DB' AND query LIKE '%pg_sleep(60)%' AND pid<>pg_backend_pid()" >/dev/null
wait "$SLEEPER" 2>/dev/null || true
[[ "$(state)" == "$BEFORE" ]]

# A second, independently initialised server with a logical copy of the same database, name and OID. It is built
# before the review, so that the review is still current when it is tried there.
OTHER_STARTED=true
other up -d --wait --wait-timeout 120 postgres
other build -q migrate >/dev/null
other exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE $POSTGRES_DB" -c "CREATE DATABASE $POSTGRES_DB OID = $1"' sh "$OID" >/dev/null
compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > "$WORK/copy.dump"
other exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error' < "$WORK/copy.dump"
# Run one of the helpers above against the second server.
on_other() { local PROJECT=$OTHER_PROJECT; "$@"; }
[[ "$(on_other sql "SELECT oid FROM pg_database WHERE datname='$BUTLER_POSTGRES_DB'")" == "$OID" ]]
[[ "$(on_other state)" == "$BEFORE" ]]
# portable_refused <kind> <plan from the first server> <decision> [selection...]
portable_refused() {
  local kind=$1 plan=$2 decision=$3 issued there before
  shift 3
  issued=$(jq -r .issued_at <<<"$plan")
  before=$(on_other state)
  there=$(on_other isolated "$kind" "$@" --issued-at "$issued")
  # The same rows at the same issue time: only the cluster, and so the hash, differs.
  [[ "$(jq -S 'del(.cluster_id,.reviewed_hash)' <<<"$there")" == "$(jq -S 'del(.cluster_id,.reviewed_hash)' <<<"$plan")" ]]
  [[ "$(jq -r .cluster_id <<<"$there")" != "$(jq -r .cluster_id <<<"$plan")" ]]
  on_other expect_refused 1 'failed' isolated "$kind" "$@" --issued-at "$issued" --reviewed-hash "$(jq -r .reviewed_hash <<<"$plan")" --decision "$decision"
  [[ "$(on_other state)" == "$before" ]]
}

# Dry run: a plan only. Apply: exactly once. Replay of the same review: refused, nothing more changes.
PLAN=$(isolated sessions)
[[ "$(jq -r '.items | length' <<<"$PLAN")" == 1 && "$(jq -r .mode <<<"$PLAN")" == restored_session_quarantine_plan ]]
[[ "$(state)" == "$BEFORE" ]]
portable_refused sessions "$PLAN" revoke_restored_sessions
# The same server and review under another production-class environment: refused, nothing changes.
expect_refused 1 'failed' compose run --rm -T -e BUTLER_ENV=staging migrate python -m app.restore_isolated sessions --environment staging \
  --restored-database "$BUTLER_POSTGRES_DB" --database-oid "$OID" --live-database butler --operator "$OPERATOR" \
  --issued-at "$(jq -r .issued_at <<<"$PLAN")" --reviewed-hash "$(jq -r .reviewed_hash <<<"$PLAN")" --decision revoke_restored_sessions
[[ "$(state)" == "$BEFORE" ]]
apply_sessions() { isolated sessions --issued-at "$(jq -r .issued_at <<<"$PLAN")" --reviewed-hash "$(jq -r .reviewed_hash <<<"$PLAN")" --decision revoke_restored_sessions; }
RECEIPT=$(apply_sessions)
[[ "$(jq -r .mode <<<"$RECEIPT")" == restored_sessions_revoked && "$(jq .session_set_clear_at_commit <<<"$RECEIPT")" == true ]]
AFTER=$(state)
[[ "$(jq .unrevoked <<<"$AFTER")" == 0 && "$(jq .session_audits <<<"$AFTER")" == 1 ]]
expect_refused 1 'failed' apply_sessions
[[ "$(state)" == "$AFTER" ]]

EXEC_ARGS=(--scope household_shared --approval "$APPROVAL" --job "$JOB")
PLAN=$(isolated execution "${EXEC_ARGS[@]}")
[[ "$(jq '[.items[] | select(.changes_required)] | length' <<<"$PLAN")" == 2 ]]
[[ "$(state)" == "$AFTER" ]]
portable_refused execution "$PLAN" quarantine_restored_execution "${EXEC_ARGS[@]}"
apply_execution() { isolated execution "${EXEC_ARGS[@]}" --issued-at "$(jq -r .issued_at <<<"$PLAN")" --reviewed-hash "$(jq -r .reviewed_hash <<<"$PLAN")" --decision quarantine_restored_execution; }
RECEIPT=$(apply_execution)
[[ "$(jq -r .mode <<<"$RECEIPT")" == restored_noop_execution_quarantined ]]
DONE=$(state)
[[ "$(jq -r .approval <<<"$DONE")" == cancelled && "$(jq -r .job <<<"$DONE")" == dead_letter && "$(jq -r .outbox <<<"$DONE")" == dead_letter && "$(jq .execution_audits <<<"$DONE")" == 1 ]]
expect_refused 1 'failed' apply_execution
[[ "$(state)" == "$DONE" ]]
echo 'Isolated production-class recovery drill passed'
