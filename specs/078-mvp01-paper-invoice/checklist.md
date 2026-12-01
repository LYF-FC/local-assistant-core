# Checklist — spec 078 (requirements quality)

- [x] Every requirement names its owner decision (D1–D9) or states that it is an engineering choice (A-1..A-4, with A-4 unresolved).
- [x] Backend, migrations, `pdf_worker`, security controls: none changed (verify with the changed-paths list).
- [x] Real vs simulated labelled everywhere: engines real on synthetic bytes; destination, model, calendar simulated.
- [x] No accuracy claim for OCR; "not verified confinement" for seccomp; "metadata only" for filing; restart = SIGKILL/container only.
- [x] Fixtures synthetic, deterministic, checksummed, ≤128 KiB, distinct invoice numbers and Message-IDs.
- [x] Unknown is not zero stated on the review form, plan, filing view and guide.
- [x] Waiting/unavailable/empty never rendered as failed.
- [x] Owner steps are browser-only apart from the printed `scripts/mvp01-owner.sh` commands; ≤3 sign-ins.
- [ ] Owner acceptance (owner only).

## Bounded original-view follow-up (agent checks; live/CI and acceptance pending)

- [x] The 20-second limit starts before pdf.js engine/module loading; original-byte HTTP fetching is not described as bounded by it.
- [x] Timeout, Hide, document changes and unmount retain bounded cleanup and prevent stale output.
- [x] Entirely white/transparent rendered output is visibly refused; normal text/scanned pages retain positive coverage.
- [ ] Unit/fake-loader, actual pdf.js browser and live rehearsal results are distinguished at the exact reviewed head; skips remain explicit.
- [x] General legibility and R6's broad outcome are not called proven; legitimate blank-page refusal and unreadable non-blank content remain stated limits.
- [ ] Master/register evidence pointers and generated views match the final bounded change without feature-count or acceptance promotion.
