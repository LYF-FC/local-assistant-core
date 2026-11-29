#!/usr/bin/env bash
# One entry point for a clean developer host. Every step is explicit; nothing here deletes, pushes or provisions.
#   bash scripts/readiness/dev.sh preflight|setup|test|build|harness-check|leftovers
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

# Only `setup` downloads. uv must never fetch a Python by itself, and the version is pinned.
export UV_PYTHON_DOWNLOADS=never
PY=3.12
run() { uv run --no-sync --offline --python "$PY" --no-python-downloads "$@"; }

say() { printf '[readiness] %s\n' "$*"; }
die() { printf '[readiness] ERROR: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "$1 is not installed; run: bash scripts/readiness/dev.sh preflight"; }

case "${1:-}" in
  preflight)
    exec python3 -B scripts/readiness/preflight.py --phase "${2:-all}"
    ;;
  setup)
    # DOWNLOADS dependencies from the package registries, from the committed lock files only.
    need uv; need npm
    say "downloading locked backend dependencies"
    (cd backend && uv sync --locked --extra dev --python "$PY" --no-python-downloads)
    say "downloading locked frontend dependencies (install scripts disabled)"
    (cd frontend && npm ci --ignore-scripts)
    ;;
  test)
    need uv; need npm
    [ -d backend/.venv ] && [ -d frontend/node_modules ] || die "run 'setup' first"
    # uv would only warn and use a wrong environment with --no-sync, so the version is checked here.
    backend/.venv/bin/python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' || die "backend/.venv is not Python $PY; run 'setup'"
    # Every step runs even after a failure, and the end says what passed, what failed and what was not run.
    # Exit status: 0 everything ran and passed, 1 something failed, 3 nothing failed but some tests were NOT RUN.
    failed="" notrun=0
    step() {
      local name="$1" dir="$2"; shift 2
      if (cd "$dir" && "$@"); then say "PASS: $name"; else say "FAIL: $name"; failed="$failed $name;"; fi
    }
    deselect=()
    if [ "$(uname -s)" = Darwin ]; then
      while IFS= read -r item; do
        case "$item" in
          ''|'#'*) continue ;;
          *::*) deselect+=("--deselect=$item") ;;
          *) deselect+=("--ignore=$item") ;;
        esac
        notrun=$((notrun + 1))
      done < scripts/readiness/macos-not-run.txt
    fi
    step "backend lint" backend run ruff check . ../pdf-worker
    step "backend format" backend run ruff format --check . ../pdf-worker
    step "backend unit tests" backend run pytest -m 'not integration' --allow-unix-socket ${deselect[@]+"${deselect[@]}"}
    step "frontend unit tests" frontend npm test
    step "repository policy" backend run python ../scripts/check_repository.py
    if [ "$notrun" -gt 0 ]; then
      say "NOT RUN on macOS (Linux-only; this is not a pass), $notrun entries:"
      grep -v '^#' scripts/readiness/macos-not-run.txt | sed 's/^/[readiness]   /'
      say "CI on Linux runs them."
    fi
    if [ -n "$failed" ]; then say "RESULT: FAILED:$failed"; exit 1; fi
    if [ "$notrun" -gt 0 ]; then say "RESULT: INCOMPLETE. What ran passed; the tests listed above were not run."; exit 3; fi
    say "RESULT: all steps ran and passed"
    ;;
  build)
    need npm
    [ -d frontend/node_modules ] || die "run 'setup' first"
    (cd frontend && npm run build)
    say "container images are built by the development stack itself: bash scripts/first-run.sh (see docs/MAC_MINI_READINESS.md)"
    ;;
  harness-check)
    # No model: unit tests of the harness and of these helpers.
    python3 -B scripts/cobrain/test_cobrain.py
    python3 -B scripts/readiness/test_readiness.py
    ;;
  leftovers)
    # Lists only. Removal is a decision for the person reading the list.
    need docker
    say "harness sandbox containers (expected: none)"
    docker ps -a --filter label=cobrain=1 --format '{{.Names}} {{.Status}}'
    say "compose projects"
    docker compose ls --all
    if command -v ollama >/dev/null 2>&1; then
      say "loaded models (expected: none when idle)"
      ollama ps
      say "stored models"
      ollama list
    fi
    say "nothing was removed"
    ;;
  *)
    say "usage: bash scripts/readiness/dev.sh preflight [dev|inference|all] | setup | test | build | harness-check | leftovers"
    exit 2
    ;;
esac
