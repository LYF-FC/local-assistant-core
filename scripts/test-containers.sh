#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export BUTLER_ENV=test
export BUTLER_RECORDING_LANE="${BUTLER_RECORDING_LANE:-real-stack}"
# shellcheck source=scripts/recording-env.sh
. scripts/recording-env.sh
export BUTLER_POSTGRES_PASSWORD=synthetic-ci-only-password-0123456789
export BUTLER_POSTGRES_DB=butler_test_container
export BUTLER_RUNTIME_PASSWORD=synthetic-runtime-only-password-0123456789
export BUTLER_HTTP_PORT=18080
export BUTLER_HTTPS_PORT=18443
export BUTLER_AUTH_ORIGIN=https://localhost:18443
export BUTLER_E2E_ORIGIN=https://localhost:18443
export BUTLER_E2E_HTTP_ORIGIN=http://127.0.0.1:18080
BUTLER_CI_CA_DIR=$(mktemp -d)
export BUTLER_CI_CA_FILE="$BUTLER_CI_CA_DIR/root.crt"
export COMPOSE_PROJECT_NAME=butler-ci
export BUTLER_SPEECH_ENABLED=false
# Spec 127: read only by external-access.override.yml. Synthetic, and on loopback in this disposable stack.
export BUTLER_EXTERNAL_HOST=butler.example.test
export BUTLER_LAN_ADDRESS=127.0.0.1
export BUTLER_LAN_PORT=19444
export BUTLER_PROXY_SECRET=5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e
export BUTLER_OIDC_ISSUER=https://idp.localhost:19443
export BUTLER_PROVIDER_HOST=idp.localhost
export BUTLER_PROVIDER_ADDRESS=172.29.249.5:19443
compose() { docker compose -f infra/core/compose.yml "$@"; }
pdf_compose() { docker compose -f infra/core/compose.yml -f infra/core/document-archive.override.yml -f infra/core/pdf-ingestion.override.yml "$@"; }
ocr_compose() { docker compose -f infra/core/compose.yml -f infra/core/document-archive.override.yml -f infra/core/pdf-ingestion.override.yml -f infra/core/ocr-background.override.yml --profile ocr-candidate "$@"; }
oidc_compose() { docker compose -f infra/core/compose.yml -f infra/core/oidc-fake-provider.override.yml "$@"; }
external_compose() { docker compose -f infra/core/compose.yml -f infra/core/external-access.override.yml -f infra/core/external-access-synthetic.override.yml "$@"; }
erasure_compose() { docker compose -f infra/core/compose.yml -f infra/core/erasure-guard.override.yml "$@"; }
answers_compose() { docker compose -f infra/core/compose.yml -f infra/core/answers-synthetic.override.yml "$@"; }
archive_compose() { docker compose -f infra/core/compose.yml -f infra/core/document-archive.override.yml "$@"; }
synthetic_compose() { docker compose -f infra/core/compose.yml -f infra/core/work-synthetic.override.yml "$@"; }
review_compose() { docker compose -f infra/core/compose.yml -f infra/core/work-synthetic.override.yml -f infra/core/work-draft-review.override.yml -f infra/core/work-draft-confirmation.override.yml -f infra/core/work-context-preview.override.yml -f infra/core/work-synthetic-capture.override.yml -f infra/core/work-note-changes.override.yml -f infra/core/work-notes-interface.override.yml "$@"; }
cleanup() {
  status=$?
  set +e
  if [[ "$status" != 0 ]]; then compose logs --no-color --tail 80; fi
  [[ -z "${SYNTHETIC_OLLAMA:-}" ]] || kill "$SYNTHETIC_OLLAMA" 2>/dev/null
  docker compose -f infra/core/compose.yml -f infra/core/childcare-model.override.yml --profile childcare-model down --volumes --remove-orphans
  answers_compose down --volumes --remove-orphans
  external_compose down --volumes --remove-orphans
  oidc_compose down --volumes --remove-orphans
  ocr_compose down --volumes --remove-orphans
  pdf_compose down --volumes --remove-orphans
  archive_compose down --volumes --remove-orphans
  synthetic_compose down --volumes --remove-orphans
  rm -rf "$BUTLER_CI_CA_DIR"
  butler_recording_index
  return "$status"
}
trap cleanup EXIT
compose config --quiet
compose up --build -d --wait --wait-timeout 180
curl --fail --silent --retry 10 --retry-connrefused --retry-delay 1 http://127.0.0.1:18080/api/v1/live
curl --fail --silent http://127.0.0.1:18080/api/v1/health
curl --fail --silent http://127.0.0.1:18080/ >/dev/null
STATUS=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:18080/api/v1/speech/synthesize)
[[ "$STATUS" == 503 ]]
[[ "$(compose exec -T api id -u)" == 10001 ]]
[[ "$(compose exec -T web id -u)" == 101 ]]
# Export only the public CA; never export the volume or a private key.
compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
curl --fail --silent --cacert "$BUTLER_CI_CA_FILE" "$BUTLER_E2E_ORIGIN/api/v1/health"
# Spec 122 (provisional number): OIDC sign-in is off by default, so every route answers 404.
for OIDC_PATH in status login callback browser enroll; do
  [[ "$(curl -s -o /dev/null -w '%{http_code}' --cacert "$BUTLER_CI_CA_FILE" "$BUTLER_E2E_ORIGIN/api/v1/auth/oidc/$OIDC_PATH")" == 404 ]]
done
# The TLS CA is deliberately not trusted by the system curl store.
if curl --fail --silent "$BUTLER_E2E_ORIGIN/api/v1/health" >/dev/null 2>&1; then
  echo 'Unexpected global trust of synthetic CA' >&2; exit 1
fi
STATUS=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -H "Origin: $BUTLER_AUTH_ORIGIN" -H 'X-Forwarded-Proto: https' -H 'X-Forwarded-For: 198.51.100.5' -d '{}' http://127.0.0.1:18080/api/v1/auth/session)
[[ "$STATUS" == 400 ]]
STATUS=$(curl --cacert "$BUTLER_CI_CA_FILE" -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -H 'Origin: https://other.invalid' -d '{}' "$BUTLER_E2E_ORIGIN/api/v1/auth/session")
[[ "$STATUS" == 403 ]]
# A data-network peer cannot impersonate Caddy by supplying forwarding headers.
compose run --rm -T migrate python - <<'PY'
import urllib.request, urllib.error
request=urllib.request.Request('http://api:8000/api/v1/auth/session', data=b'{}', headers={'Content-Type':'application/json','Origin':'https://localhost:18443','Host':'localhost:18443','X-Forwarded-Proto':'https'})
try:
    urllib.request.urlopen(request,timeout=5)
except urllib.error.HTTPError as error:
    assert error.code == 400
else:
    raise AssertionError('Untrusted forwarding headers were accepted')
PY
if [[ "${BUTLER_BROWSER_TESTS:-0}" == 1 ]]; then
  compose run --rm -T migrate python - seed < scripts/browser-fixtures.py
  # The optional reminder service remains stopped by default; exercise two actual one-shot processes.
  [[ -z "$(compose ps --status running --services | sed -n '/^reminder_worker$/p')" ]]
  compose --profile reminders build reminder_worker
  [[ "$(compose --profile reminders run --rm -T --no-deps reminder_worker id -u)" == 10001 ]]
  compose run --rm -T migrate python - seed < scripts/reminder-browser-fixtures.py
  # Spec 128: the first pass runs as the family installation would and must deliver; the second must find nothing.
  compose --profile reminders run --rm -T --no-deps -e BUTLER_ENV=family_alpha reminder_worker python -m app.reminder_worker --once
  compose --profile reminders run --rm -T --no-deps reminder_worker python -m app.reminder_worker --once
  compose run --rm -T migrate python - check < scripts/reminder-browser-fixtures.py
  if compose --profile reminders run --rm -T --no-deps reminder_worker python - check < scripts/reminder-browser-fixtures.py >/dev/null 2>&1; then
    echo 'Runtime account unexpectedly accepted the privileged synthetic fixture' >&2; exit 1
  fi
  bash scripts/test-ci-browser.sh
  # Attention inbox (spec 071): synthetic failed/unknown records and pending approvals are seeded through
  # the privileged migration container only. The default run above skips e2e/inbox.spec.ts, which runs in its
  # own phase with a fresh disposable login budget (the default run uses the whole per-source window); the
  # same container then proves the real run changed no approval, filing, notification, reminder or document row.
  compose run --rm -T migrate python - seed < scripts/inbox-browser-fixtures.py
  compose run --rm -T migrate python - fresh-login-budget < scripts/inbox-browser-fixtures.py
  # Home dashboard (spec 106) shares this phase: same synthetic records, same fresh login budget, same read-only check below.
  BUTLER_INBOX_BROWSER_TESTS=1 bash scripts/test-ci-browser.sh inbox.spec.ts home-dashboard.spec.ts
  compose run --rm -T migrate python - check < scripts/inbox-browser-fixtures.py
  # Separate opt-in archive phase, with a fresh bounded synthetic identity budget.
  compose down --volumes --remove-orphans
  archive_compose up -d --wait --wait-timeout 180
  archive_compose run --rm -T --no-deps api python -m app.document_archive /var/lib/butler-document-archive
  archive_compose run --rm -T migrate python - seed < scripts/browser-fixtures.py
  archive_compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  BUTLER_DOCUMENT_ARCHIVE_BROWSER_TESTS=1 bash scripts/test-ci-browser.sh document-archive.spec.ts
  archive_compose down --volumes --remove-orphans
  # Explicit offline parser phase: no database credentials, TCP network or archive mount in worker.
  pdf_compose up --build -d --wait --wait-timeout 240
  pdf_compose run --rm -T --no-deps api python -m app.document_archive /var/lib/butler-document-archive
  pdf_compose run --rm -T migrate python - seed < scripts/browser-fixtures.py
  PDF_WORKER_ID=$(pdf_compose ps -q pdf_worker)
  [[ "$(docker inspect --format '{{.HostConfig.NetworkMode}}' "$PDF_WORKER_ID")" == none ]]
  [[ "$(pdf_compose exec -T pdf_worker id -u)" == 10001 ]]
  pdf_compose exec -T pdf_worker python - <<'PYPDFPARENT'
try:
    with open('/proc/1/mem', 'rb') as source:
        source.read(1)
except PermissionError:
    print('Parser parent memory is protected')
else:
    raise AssertionError('Parser parent memory was readable')
PYPDFPARENT
  if pdf_compose exec -T pdf_worker env | sed -n '/^BUTLER_POSTGRES_/p' | read -r _; then
    echo 'Parser unexpectedly received database configuration' >&2; exit 1
  fi
  python3 scripts/pdf-worker-cases.py > "$BUTLER_CI_CA_DIR/pdf-cases.json"
  pdf_compose run --rm -T --no-deps -v "$PWD/scripts/pdf-worker-checks.py:/opt/check.py:ro" -v "$PWD/backend/tests/pdf_fixtures.py:/opt/pdf_fixtures.py:ro" pdf_worker python /opt/check.py < "$BUTLER_CI_CA_DIR/pdf-cases.json"
  pdf_compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  BUTLER_PDF_BROWSER_TESTS=1 BUTLER_PDF_BROWSER_CASES="$BUTLER_CI_CA_DIR/pdf-cases.json" bash scripts/test-ci-browser.sh pdf-ingestion.spec.ts binary-pdf-upload.spec.ts original-filing.spec.ts
  pdf_compose down --volumes --remove-orphans
  # Isolated background OCR candidate (spec 120, provisional number): a fresh stack with the confined PDF worker, the
  # API with the candidate flag and a separate OCR worker, so the login budget and every other phase are untouched.
  ocr_compose up --build -d --wait --wait-timeout 240
  ocr_compose run --rm -T --no-deps api python -m app.document_archive /var/lib/butler-document-archive
  ocr_compose run --rm -T migrate python - seed < scripts/browser-fixtures.py
  ocr_compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  python3 scripts/ocr-background-cases.py > "$BUTLER_CI_CA_DIR/ocr-cases.json"
  # The worker refuses to start with the flag off, and the application refuses the flag outside development/test.
  if ocr_compose run --rm -T --no-deps -e BUTLER_OCR_BACKGROUND_ENABLED=false ocr_worker python -m app.ocr_jobs --once >/dev/null 2>&1; then
    echo 'OCR worker unexpectedly started with the candidate flag off' >&2; exit 1
  fi
  if ocr_compose run --rm -T --no-deps -e BUTLER_ENV=family_alpha ocr_worker python -m app.ocr_jobs --once >/dev/null 2>&1; then
    echo 'OCR candidate flag unexpectedly accepted in the family environment' >&2; exit 1
  fi
  # Spec 124: the background reader is a separate confined process. While it is frozen, as during a long job, the
  # reader that uploads wait for still answers; and the interactive reader refuses a background request outright.
  OCR_READER_ID=$(ocr_compose ps -q pdf_ocr_worker)
  [[ "$(docker inspect --format '{{.HostConfig.NetworkMode}}' "$OCR_READER_ID")" == none ]]
  [[ "$(ocr_compose exec -T pdf_ocr_worker id -u)" == 10001 ]]
  ocr_compose pause pdf_ocr_worker
  ocr_compose exec -T -e BUTLER_LANE_CASES="$(python3 -c 'import json,sys; print(next(c["original"] for c in json.load(open(sys.argv[1])) if c["name"] == "scan-1"))' "$BUTLER_CI_CA_DIR/ocr-cases.json")" api python - <<'PYLANES'
import base64
import os
import time

from app import pdf_ingestion

original = base64.b64decode(os.environ["BUTLER_LANE_CASES"])
started = time.monotonic()
upload, _ = pdf_ingestion.extract(original)
assert upload["status"] == "no_text", upload["status"]
short, text = pdf_ingestion.extract(original, ocr=True)
assert short["status"] == "ready" and text.strip(), short["status"]
assert time.monotonic() - started < 20
wrong, _ = pdf_ingestion.extract(original, background=True)
assert wrong["status"] == "unavailable", wrong["status"]
print("Uploads are read while the background reader is busy")
PYLANES
  ocr_compose unpause pdf_ocr_worker
  # A queued job is a database row: it survives a stopped worker and a restarted API, and completes afterwards.
  ocr_compose stop ocr_worker
  BUTLER_OCR_SUBMITTED=$(python3 scripts/ocr-candidate-evidence.py submit --origin "$BUTLER_E2E_ORIGIN" --cases "$BUTLER_CI_CA_DIR/ocr-cases.json" --case scan-12)
  ocr_compose restart api
  ocr_compose up -d --wait --wait-timeout 120 api
  ocr_compose up -d --build --no-deps ocr_worker
  BUTLER_OCR_DOCUMENT=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["document"])' "$BUTLER_OCR_SUBMITTED")
  python3 scripts/ocr-candidate-evidence.py wait --origin "$BUTLER_E2E_ORIGIN" --document "$BUTLER_OCR_DOCUMENT" --timeout 240
  BUTLER_OCR_BACKGROUND_BROWSER_TESTS=1 BUTLER_OCR_BROWSER_CASES="$BUTLER_CI_CA_DIR/ocr-cases.json" bash scripts/test-ci-browser.sh ocr-background.spec.ts
  ocr_compose down --volumes --remove-orphans
  # Spec 122 (provisional number): OIDC sign-in with a fake provider behind its own throwaway TLS authority. The API is
  # started with the feature on and trusts only that authority; the browser imports its public certificate separately.
  oidc_compose up --build -d --wait --wait-timeout 240
  oidc_compose run --rm -T migrate python - seed < scripts/oidc-browser-fixtures.py
  oidc_compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  BUTLER_OIDC_PROVIDER_CA="$BUTLER_CI_CA_DIR/oidc-provider.crt"
  oidc_compose cp fake_idp:/var/lib/butler-synthetic-filing/ca.crt "$BUTLER_OIDC_PROVIDER_CA"
  # The private authority option is refused outside development and test.
  BUTLER_OIDC_REFUSAL=$(oidc_compose run --rm -T --no-deps -e BUTLER_ENV=family_alpha api python -c 'import app.config' 2>&1 || true)
  [[ "$BUTLER_OIDC_REFUSAL" == *"development or test option"* ]] || { echo 'OIDC authority file was not refused in the family environment' >&2; exit 1; }
  BUTLER_OIDC_BROWSER_TESTS=1 BUTLER_CI_EXTRA_CA_FILE="$BUTLER_OIDC_PROVIDER_CA" bash scripts/test-ci-browser.sh oidc-sign-in.spec.ts
  oidc_compose down --volumes --remove-orphans
  # Spec 127: the same fake provider on the far side of the relay, and a script that plays the household reverse proxy.
  external_compose up --build -d --wait --wait-timeout 240
  external_compose run --rm -T migrate python - seed < scripts/oidc-browser-fixtures.py
  external_compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  external_compose cp fake_idp:/var/lib/butler-synthetic-filing/ca.crt "$BUTLER_OIDC_PROVIDER_CA"
  [[ "$(external_compose exec -T provider_relay id -u)" == 10001 ]]
  BUTLER_OIDC_PROVIDER_CA="$BUTLER_OIDC_PROVIDER_CA" python3 -B scripts/external-access-stack.py
  external_compose down --volumes --remove-orphans
  # Fresh local-only simulated model phase; no existing host runtime is contacted.
  answers_compose up --build -d --wait --wait-timeout 180
  if answers_compose run --rm -T --no-deps api python - seed < scripts/browser-fixtures.py >/dev/null 2>&1; then
    echo "Runtime account unexpectedly accepted privileged browser provisioning" >&2; exit 1
  fi
  answers_compose run --rm -T migrate python - seed < scripts/browser-fixtures.py
  answers_compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  # Explicit one-shot recurrence processes; default stack still starts neither worker.
  [[ -z "$(answers_compose ps --status running --services | sed -n '/^routine_worker$/p')" ]]
  if answers_compose run --rm -T --no-deps api python - seed < scripts/routine-browser-fixtures.py >/dev/null 2>&1; then
    echo 'Runtime account unexpectedly accepted the privileged routine fixture' >&2; exit 1
  fi
  answers_compose run --rm -T migrate python - seed < scripts/routine-browser-fixtures.py
  answers_compose --profile routines build routine_worker
  # Spec 128: as above, the first pass runs in the family environment.
  answers_compose --profile routines run --rm -T --no-deps -e BUTLER_ENV=family_alpha routine_worker python -m app.routine_worker --once
  answers_compose --profile routines run --rm -T --no-deps routine_worker python -m app.routine_worker --once
  answers_compose run --rm -T migrate python - check < scripts/routine-browser-fixtures.py
  # Calendar cases share this existing fresh phase, preserving real login rate limits.
  BUTLER_ANSWERS_BROWSER_TESTS=1 BUTLER_CALENDAR_BROWSER_TESTS=1 BUTLER_ROUTINES_BROWSER_TESTS=1 BUTLER_INVOICE_BROWSER_TESTS=1 BUTLER_INSTALLATION_BROWSER_TESTS=1 BUTLER_EMAIL_BROWSER_TESTS=1 bash scripts/test-ci-browser.sh answers.spec.ts calendars.spec.ts routines.spec.ts invoices.spec.ts emails.spec.ts installation.spec.ts
  answers_compose down --volumes --remove-orphans
  # Approvals screen (spec 088): its own fresh stack, so no other household approval is pending and
  # the shared login budget is untouched.
  compose down --volumes --remove-orphans
  compose up -d --wait --wait-timeout 180
  compose run --rm -T migrate python - seed < scripts/browser-fixtures.py
  compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  BUTLER_APPROVALS_BROWSER_TESTS=1 bash scripts/test-ci-browser.sh approvals.spec.ts
  # Childcare journal (spec 121, migration 0057): its own fresh stack. The synthetic parents,
  # the journal and its memberships are provisioned through the privileged migration container only; the
  # runtime account must refuse the same provisioning. Afterwards the same container checks the committed
  # result and that no journal content reached the audit trail.
  compose down --volumes --remove-orphans
  compose up -d --wait --wait-timeout 180
  compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  if compose run --rm -T --no-deps api python - seed < scripts/care-browser-fixtures.py >/dev/null 2>&1; then
    echo 'Runtime account unexpectedly accepted privileged care journal provisioning' >&2; exit 1
  fi
  compose run --rm -T migrate python - seed < scripts/care-browser-fixtures.py
  BUTLER_CARE_BROWSER_TESTS=1 bash scripts/test-ci-browser.sh care-journal.spec.ts
  # Note import (spec 121): a second run in the same fresh journal, after the typed test, so the two do not
  # race for the same timeline. The .docx files are synthetic and built inside the test.
  BUTLER_CARE_BROWSER_TESTS=1 bash scripts/test-ci-browser.sh care-import.spec.ts
  # Spec 143: the same journal read by a local model, through the real relay and networks, with an invented Ollama.
  python3 -B scripts/synthetic-ollama.py 11434 & SYNTHETIC_OLLAMA=$!
  model_compose() { BUTLER_CHILDCARE_MODEL_ENABLED=true docker compose -f infra/core/compose.yml -f infra/core/childcare-model.override.yml --profile childcare-model "$@"; }
  model_compose up -d --wait --wait-timeout 180 api childcare_model_relay
  # The API itself has no way to the host: only the relay does.
  if model_compose exec -T api python -c "import socket; socket.create_connection(('host.docker.internal', 11434), 3)" 2>/dev/null; then
    echo 'The API reached the host model without the relay' >&2; exit 1
  fi
  BUTLER_CARE_MODEL_BROWSER_TESTS=1 bash scripts/test-ci-browser.sh care-model.spec.ts
  # The choice outlives a new relay container, and nothing a parent wrote is in the relay's log.
  model_compose up -d --force-recreate --no-deps childcare_model_relay
  sleep 3
  model_compose exec -T childcare_model_relay python -c "from app.care_model_relay import CHOICE; assert b'someone/brand-new:12b' in CHOICE.read_bytes()"
  if model_compose logs childcare_model_relay | grep -ciE 'pear|diaper' >/dev/null; then echo 'The relay logged what a parent wrote' >&2; exit 1; fi
  kill "$SYNTHETIC_OLLAMA"
  model_compose stop childcare_model_relay
  compose run --rm -T migrate python - check < scripts/care-browser-fixtures.py
  # Full erase and the guard against older backups (spec 142), on the journal the browser tests filled. The guard
  # refuses to start the API without a record, and when an older backup brings the erased journal back.
  export BUTLER_ERASURE_FOLDER="$(mktemp -d)"
  chmod 0777 "$BUTLER_ERASURE_FOLDER"  # the container writes as its own account
  erasure() { erasure_compose run --rm -T -v "$BUTLER_ERASURE_FOLDER:/erasures" migrate python -m app.care_erasure --environment test "$@" --record /erasures/erased-journals.jsonl; }
  # `up --wait` can end without an error although the container never became healthy, so its exit status proves
  # nothing here. What counts is the container itself, its health and whether the endpoint answers.
  guarded_start() { compose stop api >/dev/null 2>&1; erasure_compose up -d api; API_CONTAINER=$(erasure_compose ps -aq api); }
  api_health() { docker inspect --format '{{.State.Health.Status}}' "$API_CONTAINER"; }
  api_answers() { curl --fail --silent --max-time 2 http://127.0.0.1:18080/api/v1/live >/dev/null; }
  api_said() { docker logs --since "$(docker inspect --format '{{.State.StartedAt}}' "$API_CONTAINER")" "$API_CONTAINER" 2>&1 | grep -cF "$1" >/dev/null; }
  stays_closed() {
    for _ in $(seq 1 20); do
      if [[ "$(api_health)" == healthy ]] || api_answers; then echo "The API opened: $1" >&2; exit 1; fi
      sleep 1
    done
    [[ "$(docker inspect --format '{{.State.Running}}' "$API_CONTAINER")" == true ]] || { echo "The API's container is not running: $1" >&2; exit 1; }
    api_said "$2" || { echo "The API gave another reason: $1" >&2; exit 1; }
  }
  opens() {
    for _ in $(seq 1 120); do
      if [[ "$(api_health)" == healthy ]] && api_answers; then return 0; fi
      sleep 1
    done
    echo "The API stayed closed: $1" >&2; exit 1
  }
  guarded_start
  stays_closed 'without a record of erased journals' 'The record of erased journals is missing or unreadable'
  erasure init
  guarded_start
  opens 'with a new record'
  compose exec -T postgres sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$BUTLER_ERASURE_FOLDER/older.dump"
  # Spec 143: a restore of the database ends the choice of a model, although the relay's own volume survives it.
  model_stamp() { compose run --rm -T migrate python -c 'from app.care_model import database_stamp
from app.db import SessionLocal
with SessionLocal() as db:
    print(database_stamp(db))' | tr -d '\r'; }
  STAMP=$(model_stamp)
  [[ "$STAMP" =~ ^[a-f0-9]{64}$ && "$(model_stamp)" == "$STAMP" ]]
  CARE_JOURNAL=$(compose run --rm -T migrate python -c 'from sqlalchemy import select
from app.db import SessionLocal
from app.models import CareJournal
with SessionLocal() as db:
    print(db.scalars(select(CareJournal.id)).one())' | tr -d '\r')
  compose run --rm -T migrate python -c 'import sys
from sqlalchemy import select
from app import care_journal
from app.db import SessionLocal
from app.models import CareJournal
with SessionLocal() as db:
    document, _ = care_journal.export_document(db, db.scalars(select(CareJournal)).one())
sys.stdout.buffer.write(care_journal.export_bytes(document))' > "$BUTLER_ERASURE_FOLDER/export.json"
  if erasure erase --journal-id "$CARE_JOURNAL" --confirm "$CARE_JOURNAL" <<<'{}'; then
    echo 'A journal was erased without its complete export' >&2; exit 1
  fi
  # The API's own account, with the API's own entrypoint: the check passes, and the erase is refused by the database.
  code=0
  erasure_compose run --rm -T --no-deps api python -m app.care_erasure --environment test erase \
    --record /erasures/erased-journals.jsonl --journal-id "$CARE_JOURNAL" --confirm "$CARE_JOURNAL" < "$BUTLER_ERASURE_FOLDER/export.json" || code=$?
  [[ "$code" == 4 ]] || { echo "The runtime account could erase a journal, or was refused for another reason ($code)" >&2; exit 1; }
  erasure erase --journal-id "$CARE_JOURNAL" --confirm "$CARE_JOURNAL" < "$BUTLER_ERASURE_FOLDER/export.json"
  guarded_start
  opens 'after the erase'
  compose stop api
  compose exec -T postgres sh -c 'dropdb --force -U "$POSTGRES_USER" --maintenance-db=template1 "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" --maintenance-db=template1 "$POSTGRES_DB"'
  compose exec -T postgres sh -c 'pg_restore --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$BUTLER_ERASURE_FOLDER/older.dump"
  guarded_start
  stays_closed 'on a backup older than the erase' 'erased journal(s) are back'
  # Docker starts a container again by itself after a restart of the computer: no Compose, no start order. The same
  # container that ran before the restore refuses too. It says to stop Butler before any repair, because a new start
  # after the repair would open it while the restored sessions are still valid.
  docker restart "$API_CONTAINER"
  stays_closed 'restarted on a backup older than the erase' 'erased journal(s) are back'
  api_said 'Stop Butler before you repair anything'
  # docs/CHILDCARE_ERASE.md, "After restoring a backup": the API is stopped, then every step, then the start.
  stopped() { [[ "$(docker inspect --format '{{.State.Running}}' "$API_CONTAINER")" == false ]] && ! api_answers; }
  compose stop api
  erasure reconcile
  erasure check
  stopped
  butler_sql() { compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "$1"' sh "$1"; }
  sessions() { compose run --rm -T migrate python -m app.restore_sessions --environment test --restored-database "$BUTLER_POSTGRES_DB" --operator "$OPERATOR" "$@"; }
  OPERATOR=$(butler_sql "SELECT id FROM users WHERE slug='browser-care-admin'")
  [[ "$(butler_sql 'SELECT count(*) > 0 FROM auth_sessions WHERE revoked_at IS NULL')" == t ]]
  while PLAN=$(sessions) && [[ "$(jq '.items | length' <<<"$PLAN")" != 0 ]]; do
    sessions --issued-at "$(jq -r .issued_at <<<"$PLAN")" --reviewed-hash "$(jq -r .reviewed_hash <<<"$PLAN")" --decision revoke_restored_sessions >/dev/null
  done
  [[ "$(butler_sql 'SELECT count(*) FROM auth_sessions WHERE revoked_at IS NULL')" == 0 ]]
  stopped
  guarded_start
  opens 'after the recovery steps'
  [[ "$(model_stamp)" =~ ^[a-f0-9]{64}$ && "$(model_stamp)" != "$STAMP" ]] || { echo 'The restored database looks like the old one' >&2; exit 1; }
  # The database comes up after the API, as it can after a restart of the computer: the API waits and then opens.
  compose stop postgres
  docker restart "$API_CONTAINER"
  stays_closed 'without a database' 'could not be reached'
  compose start postgres
  opens 'after the database came back'
  rm -rf "$BUTLER_ERASURE_FOLDER"
  # Independent disposable acceptance phases must not consume one shared source's
  # 30-login budget as the suite grows. Preserve the real limiter; create a fresh
  # test stack rather than clearing counters, waiting or weakening authentication.
  # All base/default-disabled acceptance checks above remain required.
  compose down --volumes --remove-orphans
  compose up -d --wait --wait-timeout 180
  compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$BUTLER_CI_CA_FILE"
  curl --fail --silent --cacert "$BUTLER_CI_CA_FILE" "$BUTLER_E2E_ORIGIN/api/v1/health"
  if curl --fail --silent "$BUTLER_E2E_ORIGIN/api/v1/health" >/dev/null 2>&1; then
    echo 'Unexpected global trust of fresh synthetic CA' >&2; exit 1
  fi
  compose run --rm -T migrate python - seed < scripts/browser-fixtures.py
  # Explicit synthetic-only adapter overlay; base POC was tested disabled above.
  synthetic_compose run --rm -T migrate python - seed < scripts/work-adapter-fixtures.py
  review_compose run --rm -T migrate python - review < scripts/work-adapter-fixtures.py
  review_compose run --rm -T migrate python - < scripts/work-meeting-fixtures.py
  review_compose up -d --no-deps --wait --wait-timeout 90 api
  BUTLER_CI_REVIEW_DRAFT=$(review_compose run --rm -T migrate python - draft-id < scripts/work-adapter-fixtures.py)
  export BUTLER_CI_REVIEW_DRAFT
  python3 scripts/test-work-adapter-tls.py present
  BUTLER_WORK_NOTES_BROWSER_TESTS=1 bash scripts/test-ci-browser.sh work-notes.spec.ts work-debrief.spec.ts work-export.spec.ts work-meeting.spec.ts work-review.spec.ts
  synthetic_compose run --rm -T migrate python - remove < scripts/work-adapter-fixtures.py
  python3 scripts/test-work-adapter-tls.py missing
fi
compose run --rm -T migrate python - seed < scripts/work-retention-fixtures.py
compose run --rm -T migrate python - container < scripts/work-restore-fixtures.py
compose run --rm -T migrate python - container < scripts/work-suppression-fixtures.py
compose run --rm -T migrate python - container < scripts/work-restored-requests-fixtures.py
compose run --rm -T migrate python - container < scripts/restored-execution-fixtures.py
compose run --rm -T migrate python - container_before < scripts/recovery-assessment-fixtures.py
compose run --rm -T migrate python - container < scripts/restored-session-fixtures.py
compose run --rm -T migrate python - container_after < scripts/recovery-assessment-fixtures.py
compose run --rm -T migrate python - < scripts/restored-credential-fixtures.py
# Isolated production-class recovery quarantine (spec 151, number provisional): own project, server and volume.
bash scripts/test-isolated-recovery.sh
compose run --rm -T migrate python - container < scripts/work-source-withdrawal-fixtures.py
compose run --rm -T migrate python - container < scripts/work-source-checkpoint-fixtures.py
# Nightly backup (spec 125): real pg_dump, pg_restore --list and `alembic heads` against this disposable stack.
bash scripts/backup/test-nightly-stack.sh
echo "Development TLS/container smoke verified"
