# Tasks

- [x] T1 `frontend/recording.config.ts` and both Playwright configs use it (R1, R2)
- [x] T2 `scripts/recording.py`: layout, index, receipts, docker arguments, pack (R2, R3, R7)
- [x] T3 `scripts/recording-env.sh`; `test-containers.sh`, `test-ci-browser.sh` source it; new `test-local-browser.sh` (R3)
- [x] T4 `ci.yml` `containers` job: lane labels, self-test spec, pack + age encrypt + one-day upload guarded by the variable (R4, R8)
- [x] T5 `scripts/recording_delivery.py` and `scripts/recording_listener.py` (R5)
- [x] T6 `frontend/tools/manual-capture.mjs` and `scripts/record-manual.sh` (R6)
- [x] T7 Self-test specs `recording-selftest.spec.ts` (named in the CI mocked step) and `recording-selftest-fail.spec.ts` (R8)
- [x] T8 `scripts/test_recording.py` (11 tests), in `make policy` and the CI `scope` job
- [x] T9 `docs/BROWSER_RECORDINGS.md`
- [x] T10 Checks run and `convergence.md` written (backend step fails as in earlier slices, see convergence)
- [x] T11 `scripts/recording_event_relay.py`: outbound PR-scoped trigger, startup and per-event authenticated reconcile, calls `recording_delivery.deliver` unchanged (R5a)
- [x] T12 `Relay` tests in `scripts/test_recording.py` (5 tests, 16 in total); `docs/BROWSER_RECORDINGS.md` updated
- [x] T13 Checks run and `convergence.md` updated

## Analysis (spec, plan and tasks checked against each other, by hand)

R1–R8 each map to a task above; every task maps to a requirement. Plan decisions match the clarifications C1–C7. No migration appears in any file. R5a maps to T11, T12; C8 and C9 explain the startup read and the command being configurable. Re-checked after the relay was added: still no migration, no workflow change, no new browser test.
No new browser test other than the self-test is added; the self-test is named in the CI step that already runs the mocked lane, which is where hosted CI picks it up.
