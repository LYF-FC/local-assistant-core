# Spec 079: bounded local co-developer (first slice)

Owner-approved batch relayed on 29 November 2026 (to be recorded in `DECISIONS.md` and `PROJECT_MASTER.md` by the
governance pass; this spec does not record it itself). A supervised development aid for the remaining MVP work, not the
post-MVP multi-project Butler Code, and separate from the exact-quote answer-selector contract.

## Requirements

- R1 Input is one case declared synthetic or public: named readable and writable files, one allowlisted unittest
  command, bounded budgets. Tests are never writable. Symlinks and unsafe paths are refused.
- R2 The model has no tools. It returns one JSON reply: proposal, insufficient or conflicting, with citations, a
  validation plan and whole files. Citations are checked only for pointing at lines it was shown.
- R3 Proposed files are tested on a fresh copy in a container with no network, no bind mounts, no host environment,
  read-only root, non-root, no capabilities, and bounded memory, CPU, processes and time.
- R4 Only the test result gives `passed`. The unchanged case is tested first; a model claim, an unchanged tree, tests
  that already passed, zero, fewer or only skipped tests never do. Case folders holding grading material are refused. At most three
  iterations, fed only with real test output. `insufficient`/`conflicting` keep no edits.
- R5 Cancellation and timeouts leave no container or process and are reported truthfully. A later run removes harness
  containers whose controller is gone. Signs of a truncated input or output are marked in the record.
- R8 The abort rule (swap growth over 2 GB, free disk under 5 GB) is enforced while the model generates and while tests
  run, and sampled again before any result: a run it touched is never `passed`; the reason and the cleanup are recorded.
- R9 A model run needs the expected manifest digest beforehand and the same digest before and after. A missing,
  different, changed or uncheckable identity, like an abort, makes the record invalid infrastructure evidence
  (`evidence_valid: false`), which says nothing about model quality.
- R6 Local inference only: a loopback model server, no environment proxy, no redirects, no cloud or remote model, no
  download. The model is a swappable profile; identity, settings and resource figures are recorded.
- R7 Output is an evidence packet and a diff. Nothing is applied, committed, pushed or published.

## Status (separate facts)

Implementation: preparation merged via [PR #96](https://github.com/LYF-FC/local-assistant-core/pull/96), merge `fce97510f60ef8cd4e2422d0c6e5a2bd3ed8f83a`, reviewed head `7d379ff55f2ae42f7f2160860ef499cb1608d81b` (30 November 2026). Testing: 39 harness and 18 readiness unit tests with stand-ins
and a loopback stub, run on the author's Mac and in a Linux container, and added to the required CI `scope` job and
`make check`; the frozen suite's runner probes and its development case with a scripted stand-in were run at earlier
heads. Not tested: any real model against this revision, the abort rule against real memory pressure, anything on a Mac
mini. Integration: the preparation above only; verification and acceptance: none. No model has been selected, and nothing here is quality evidence.

Historical, on an M2 laptop at earlier heads: engineering runs of two local models on the development case all failed
(one sent a diff as file content; others answered "insufficient" or "conflicting"). The prompt was then changed to
demand whole files, files were shown unnumbered with a separate line index, and a code fence wrapping a whole file is
removed and noted: all development-case tuning, which changes the recorded prompt hash.

Results are comparable only at one harness commit: the pass rule, truncation marking, leftover sweep, abort enforcement
and identity requirement all changed after `7498161`. Budgets are still capped at 3 iterations, 900 s, context 8192 and
4096 output tokens; longer or larger profiles need a separate change.

Reviewed benchmark pairing (not in git): suite v5, manifest
`3e9986cb07327840814fd1d4dd1c8664ac2614a194edc3aa445bf3b71eb9d0c7`, with harness commit `0e4b8d6edbd30f61619744b4d12748f7f272134e`.

Open, not fixed: a sandbox container rarely not removable after an interrupt (reported truthfully); a SIGUSR1 handler
restore race; unreadable swap leaves the swap part of the abort rule unenforced.
