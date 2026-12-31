#!/usr/bin/env bash
# Disposable drill for app.restore_isolated: its own Compose project, server and volume, synthetic data only.
# Proves that a wrong, live, ambiguous or busy target is refused without a change, that a preview changes nothing,
# and that apply and its replay are exactly once. Run by scripts/test-containers.sh; also runnable alone.
set -euo pipefail
cd "$(dirname "$0")/.."
export BUTLER_ENV=production
export BUTLER_POSTGRES_DB=butler_restore_drill
export BUTLER_POSTGRES_PASSWORD=synthetic-iso-drill-only-password-0123456789
export BUTLER_RUNTIME_PASSWORD=synthetic-iso-runtime-only-password-0123456789
export COMPOSE_PROJECT_NAME=butler-ci-isolated
export BUTLER_AUTH_ORIGIN=https://localhost:28443
export BUTLER_HTTP_PORT=28080
export BUTLER_HTTPS_PORT=28443
export BUTLER_SPEECH_ENABLED=false
compose() { docker compose -f infra/core/compose.yml "$@"; }
cleanup() {
  status=$?
  set +e
  if [[ "$status" != 0 ]]; then compose logs --no-color --tail 60 postgres; fi
  jobs -p | xargs -r kill 2>/dev/null
  compose down --volumes --remove-orphans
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
BUTLER_ERR=$(mktemp)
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

# Dry run: a plan only. Apply: exactly once. Replay of the same review: refused, nothing more changes.
PLAN=$(isolated sessions)
[[ "$(jq -r '.items | length' <<<"$PLAN")" == 1 && "$(jq -r .mode <<<"$PLAN")" == restored_session_quarantine_plan ]]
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
apply_execution() { isolated execution "${EXEC_ARGS[@]}" --issued-at "$(jq -r .issued_at <<<"$PLAN")" --reviewed-hash "$(jq -r .reviewed_hash <<<"$PLAN")" --decision quarantine_restored_execution; }
RECEIPT=$(apply_execution)
[[ "$(jq -r .mode <<<"$RECEIPT")" == restored_noop_execution_quarantined ]]
DONE=$(state)
[[ "$(jq -r .approval <<<"$DONE")" == cancelled && "$(jq -r .job <<<"$DONE")" == dead_letter && "$(jq -r .outbox <<<"$DONE")" == dead_letter && "$(jq .execution_audits <<<"$DONE")" == 1 ]]
expect_refused 1 'failed' apply_execution
[[ "$(state)" == "$DONE" ]]
echo 'Isolated production-class recovery drill passed'
