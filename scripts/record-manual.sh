#!/usr/bin/env bash
# One command to record an ad hoc / planned manual-only walkthrough of a SYNTHETIC stack: video + trace into the same
# private root, then the index is updated. Nothing is recorded unless you run this.
#   scripts/record-manual.sh --url http://127.0.0.1:18080/ --label spec107-walkthrough [--spec 107] [--gate "MVP-03 manual"]
#                            [--allow-host synthetic.invalid]   (loopback is allowed by default; anything else needs this flag)
# The session uses a fresh browser context, never a personal profile.
set -euo pipefail
cd "$(dirname "$0")/.."
url="" label="" spec="" gate="" allow=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --url) url="$2"; shift 2 ;;
    --label) label="$2"; shift 2 ;;
    --spec) spec="$2"; shift 2 ;;
    --gate) gate="$2"; shift 2 ;;
    --allow-host) allow="$2"; shift 2 ;;
    *) echo "Unknown argument $1" >&2; exit 2 ;;
  esac
done
[[ -n "$url" && "$label" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "Usage: --url URL --label name (letters, digits, . _ -)" >&2; exit 2; }
export BUTLER_ENV=test BUTLER_RECORDING_LANE=manual BUTLER_RECORDING_SPEC="$spec" BUTLER_RECORDING_GATE="$gate"
# shellcheck source=scripts/recording-env.sh
. scripts/recording-env.sh
[[ -n "${BUTLER_RECORDING_RUN_DIR:-}" ]] || { echo "python3 is required to create the recording folder" >&2; exit 2; }
directory="$BUTLER_RECORDING_RUN_DIR/$(date -u +%Y%m%dT%H%M%SZ)-manual-$label"
mkdir -p -m 700 "$directory"
printf '{"schema_version":1,"config":"manual","lane":"manual","environment":"synthetic","viewport":{"width":1280,"height":720}}\n' > "$directory/invocation.json"
status=0
(cd frontend && node tools/manual-capture.mjs "$url" "$label" "$directory" "$allow") || status=$?
butler_recording_index
exit "$status"
