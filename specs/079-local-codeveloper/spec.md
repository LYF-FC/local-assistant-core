# Spec 079: bounded local co-developer (first slice)

Owner-approved batch relayed on 29 November 2026 (to be recorded in `DECISIONS.md` and `PROJECT_MASTER.md` by the
governance pass; this spec does not record it itself). A supervised development aid for the remaining MVP work, not the
post-MVP multi-project Butler Code, and separate from the exact-quote answer-selector contract.

## Requirements

- R1 Input is one case declared synthetic or public: named readable and writable files, one allowlisted unittest
  command, bounded budgets. Tests are never writable. Symlinks and unsafe paths are refused.
- R2 The model has no tools. It returns one JSON reply: proposal, insufficient or conflicting.
- R3 Proposed files are tested on a fresh copy in a container with no network, no bind mounts, no host environment,
  read-only root, non-root, no capabilities, and bounded memory, CPU, processes and time.
- R4 Only the test result gives `passed`. A model claim, an unchanged tree or "Ran 0 tests" never does. At most three
  iterations, fed only with real test output. `insufficient`/`conflicting` keep no edits.
- R5 Cancellation and timeouts leave no container or process and are reported truthfully.
- R6 Local inference only: a loopback model server, no environment proxy, no redirects, no cloud or remote model, no
  download. The model is a swappable profile; identity, settings and resource figures are recorded.
- R7 Output is an evidence packet and a diff. Nothing is applied, committed, pushed or published.

## Status (separate facts)

Implementation: first slice on an unmerged branch. Testing: unit tests, the frozen a5-brain-suite-v1 runner probes and
its development case with a scripted stand-in (no model). Integration, verification, acceptance: none. No model has
been selected or scored, and nothing here is quality evidence.
