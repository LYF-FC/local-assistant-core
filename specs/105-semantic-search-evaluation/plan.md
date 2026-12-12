# Plan

1. Contract first: `docs/SEMANTIC_SEARCH_EVALUATION.md` fixes the criteria, metrics and pass conditions, the
   fixture design and the limitations, before any code.
2. Evaluation module `backend/tests/semantic_eval_support.py`, standard library only: fixture records and
   actors, the pure authorization rules, the lexicon stub, the ephemeral index (filter, then embed, then
   score), the literal baseline, metrics and `run_evaluation()` / `render_report()`. It sits with the tests
   because it ships no product behavior; nothing under `backend/app` changes.
3. Tests `backend/tests/test_semantic_eval.py`, in the default lane (`pytest -m 'not integration'`, so inside
   `make check`): one group per criterion, negative tests (leakage, forbidden text never embedded, stale,
   refused scope and `top_k`), sensitivity checks (a deliberately broken index must fail the criteria), and a
   SQLite parity test against `memory.visible` and `documents.visible`.
4. Determinism and egress: two runs, and three subprocesses with different fixed `PYTHONHASHSEED`
   values (run with `-s -P`, not `-I`, which ignores the variable; a differing `hash()` probe proves the seeds
   applied) give a byte-identical report; sockets are blocked (the project's `--disable-socket`) and the module's imports are checked to be
   standard library only.
5. Spec folder: `spec.md`, `plan.md`, `tasks.md`, `convergence.md` and a cross-check between them.
6. Status records, the feature register and the master are updated in the A6 step.

Review correction: the embedder records calls by actor and probe query (E6 is per actor), failed reports redact
unauthorized ids and fields, and the document literal baseline is documented and tested as a casefold
approximation of the SQL predicate. Fixture-only; nothing under `backend/app` changes.

No browser test is needed: there is no frontend change. No PostgreSQL test is added: the evaluation touches no
database except the SQLite parity test, which creates no record that cannot be deleted.

No migration or grant.
