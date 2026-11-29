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
- R6 Local inference only: a loopback model server, no environment proxy, no redirects, no cloud or remote model, no
  download. The model is a swappable profile; identity, settings and resource figures are recorded.
- R7 Output is an evidence packet and a diff. Nothing is applied, committed, pushed or published.

## Status (separate facts)

Implementation: first slice on an unmerged branch. Testing: unit tests, the frozen a5-brain-suite-v1 runner probes and
its development case with a scripted stand-in (no model). Integration, verification, acceptance: none. No model has
been selected or scored, and nothing here is quality evidence. One engineering run of an existing local 7B model on
the development case failed (it sent a diff as file content, then the resource abort rule fired). The prompt was then
changed to demand whole files, then files were shown unnumbered with a separate line index and a code fence wrapping a
whole file is removed and noted: all development-case tuning, which changes the recorded prompt hash.

After head `7498161` the pass rule (verdict line, no extra skips), truncation marking and the leftover sweep changed:
results recorded at that head or earlier are not comparable with later ones.
