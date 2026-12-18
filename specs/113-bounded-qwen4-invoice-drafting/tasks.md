# Tasks: spec 113

- [x] T1 Shared `invoice_trial()` validator and the `chat_payload` / `select_passages` options.
- [x] T2 Settings, adapter profile, child stdin and parent kill deadline.
- [x] T3 Relay environment parsing, request rebuild and deadline.
- [x] T4 Compose pass-through, reviewed profile pin and `infra/core/README.md` note.
- [x] T5 Deterministic tests: defaults unchanged, invalid options, payload mismatch at the relay, non-pinned or unavailable runtime, grounded schema, timeout, malformed, refusal and truncated output, single slot, deadline alignment.
- [x] T6 Check spec, plan, tasks and code against each other; run `make check`; write `convergence.md`.
- [x] T8 Shared `invoice_option()` parser: the API settings and the relay refuse the same forms (`0`, `off`, `False`, `1.0`, `1e1`); tests for both sides.
- [x] T9 Client deadline: `localDraftDeadlineMs()` and `localDraftSetup()` follow the configured server deadline plus 8 s (20 s unset); build argument, Compose pass-through and reviewed pin; unit tests for the bounds, a draft after 20 s with a 45 s setting, abort at the deadline and manual fallback.
- [ ] T7 (A5, not done here) Cold and warm synthetic trial on the isolated Mini candidate with the pinned Qwen4.
