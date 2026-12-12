# Sourced by the browser entry points (never executed). Gives this process tree one private recording run folder and
# exports the variables frontend/recording.config.ts reads. Nested scripts reuse an existing BUTLER_RECORDING_RUN_DIR.
# Usage: BUTLER_RECORDING_LANE=real-stack . scripts/recording-env.sh
BUTLER_RECORDING_SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -z "${BUTLER_RECORDING_RUN_DIR:-}" ]] && command -v python3 >/dev/null 2>&1; then
  eval "$(python3 "$BUTLER_RECORDING_SCRIPTS/recording.py" begin --lane "${BUTLER_RECORDING_LANE:-local}" --spec "${BUTLER_RECORDING_SPEC:-}" --gate "${BUTLER_RECORDING_GATE:-}")"
fi
# Build the index when the run ends; never changes the caller's exit status.
butler_recording_index() {
  if [[ -n "${BUTLER_RECORDING_RUN_DIR:-}" ]] && command -v python3 >/dev/null 2>&1 && [[ -d "$BUTLER_RECORDING_RUN_DIR" ]]; then
    python3 "$BUTLER_RECORDING_SCRIPTS/recording.py" index "$BUTLER_RECORDING_RUN_DIR" >&2 || true
    echo "Browser recordings: $BUTLER_RECORDING_RUN_DIR (index.md)" >&2
  fi
}
