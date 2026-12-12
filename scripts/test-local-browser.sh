#!/usr/bin/env bash
# Mocked/component lane (frontend/browser, playwright.local.config.ts) with video + trace in the private recording root.
# Usage: scripts/test-local-browser.sh [playwright arguments, e.g. a spec file name]. Exit status is Playwright's.
set -uo pipefail
cd "$(dirname "$0")/.."
export BUTLER_ENV=test BUTLER_LOCAL_UI_TESTS=1
export BUTLER_RECORDING_LANE="${BUTLER_RECORDING_LANE:-mocked-local}"
# shellcheck source=scripts/recording-env.sh
. scripts/recording-env.sh
(cd frontend && npx playwright test --config playwright.local.config.ts "$@")
status=$?
butler_recording_index
exit "$status"
