#!/usr/bin/env bash
set -euo pipefail
# Spec 081: a restored older database must never regain folder write authority. Real pg_dump/pg_restore on
# the explicitly disposable CI PostgreSQL container, in databases of its own, with a temporary pilot folder.
# Synthetic data only. It says nothing about physical (volume or filesystem) rollback of the database.
[[ "${BUTLER_ENV:-}" == test && "${BUTLER_POSTGRES_DB:-}" == butler_test ]] || exit 2
CONTAINER_ID=${BUTLER_CI_POSTGRES_CONTAINER:-$(docker ps --filter ancestor=postgres:17 --format '{{.ID}}')}
[[ -n "$CONTAINER_ID" && "$CONTAINER_ID" != *$'\n'* ]] || exit 2
[[ "$(docker inspect --format '{{.Config.Image}}' "$CONTAINER_ID")" == postgres:17 ]] || exit 2
cd "$(dirname "$0")/.."
WORK=$(mktemp -d)
WORK=$(python3 -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).resolve(strict=True))' "$WORK")
SOURCE=butler_test_folder_authority
SIDE=butler_test_folder_authority_side
drop() {
  docker exec "$CONTAINER_ID" dropdb -U postgres --if-exists --force "$SOURCE" || true
  docker exec "$CONTAINER_ID" dropdb -U postgres --if-exists --force "$SIDE" || true
}
trap 'drop; rm -rf "$WORK"' EXIT
drop
RUNTIME_PASSWORD=synthetic-runtime-password-only-0123456789
mkdir -m 700 "$WORK/root"
export BUTLER_FILING_FOLDER_ROOT="$WORK/root"
export BUTLER_POSTGRES_DB="$SOURCE"

backend() { (cd backend && uv run --locked "$@"); }
fixtures() { backend python ../scripts/folder-restore-fixtures.py "$1" "$WORK/state.json"; }
roles() { BUTLER_RUNTIME_PASSWORD="$RUNTIME_PASSWORD" backend python -m app.runtime_role; }
worker() { # one real worker process with the restricted application role
  BUTLER_POSTGRES_USER=butler_runtime BUTLER_POSTGRES_PASSWORD="$RUNTIME_PASSWORD" \
    backend python -m app.filing_worker --once --destination folder "$@"
}
authority() {
  backend python -m app.folder_authority "$1" --database "$BUTLER_POSTGRES_DB" --operator "$OPERATOR" \
    --decision "$1_folder_writes"
}
released() {
  backend python -m app.folder_authority status |
    python3 -c 'import json,sys; print(str(json.load(sys.stdin)["writes_released"]).lower())'
}
dump() { docker exec "$CONTAINER_ID" pg_dump -U postgres -d "$SOURCE" --format=custom >"$1"; }
restore_in_place() {
  docker exec -i "$CONTAINER_ID" pg_restore -U postgres -d "$SOURCE" --clean --if-exists --exit-on-error --no-owner <"$1"
  roles
}
# A restored database stays closed across ordinary worker starts, restarts and reconcile-only runs.
stays_closed() {
  [[ "$(released)" == false ]]
  worker
  worker
  worker --reconcile-only
  fixtures restored
}

docker exec "$CONTAINER_ID" createdb -U postgres "$SOURCE"
backend alembic upgrade head
roles
BUTLER_FILING_FOLDER_ROOT_ID=$(backend python -m app.folder_destination init --root "$WORK/root" |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["root_id"])')
export BUTLER_FILING_FOLDER_ROOT_ID
OPERATOR=$(fixtures operator)
authority activate
fixtures seed
BUTLER_FILING_FOLDER_ALLOWED_SHA256=$(fixtures allowlist)
export BUTLER_FILING_FOLDER_ALLOWED_SHA256
[[ "$(released)" == true ]]

# Older backup: three valid pending requests, nothing published, no proof anywhere.
dump "$WORK/pending.dump"
fixtures withdraw
worker
fixtures withdrawn

# Restore into a separate new database.
docker exec "$CONTAINER_ID" createdb -U postgres "$SIDE"
docker exec -i "$CONTAINER_ID" pg_restore -U postgres -d "$SIDE" --exit-on-error --no-owner <"$WORK/pending.dump"
BUTLER_POSTGRES_DB="$SIDE" roles
BUTLER_POSTGRES_DB="$SIDE"
stays_closed
BUTLER_POSTGRES_DB="$SOURCE"

# Restore over the live database.
restore_in_place "$WORK/pending.dump"
stays_closed

# Release by the operator: the worker may write again, the restored requests never.
authority activate
[[ "$(released)" == true ]]
worker
worker
fixtures released
fixtures fresh
worker
fixtures filed

# A restore that carries a known, published, unrecorded proof: recorded read-only, never written again.
fixtures publish-unrecorded
dump "$WORK/published.dump"
restore_in_place "$WORK/published.dump"
[[ "$(released)" == false ]]
fixtures age
worker --reconcile-only
fixtures due
worker
fixtures proven

echo "Folder write authority stays closed after logical restore; a fresh request files; known proof is recorded read-only"
