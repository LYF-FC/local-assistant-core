# Spec 105 — Synthetic semantic-search contract and evaluation

CORE-10 / UI-01 / Gate 2. Source: the slice brief (proposed by the A8 planner, reviewed by A1 for MVP scope,
released under the owner's 11 December delegation; this text does not treat that as acceptance of the slice or
as an owner decision on any question listed below). Authority cited by the brief: DECISIONS.md (9 December MVP
scope decision, Search bullet), PROJECT_MASTER Gate 2, CORE-10, UI-01. Reconciled against main `16237c3`
(Spec 104 merged in PR #139). Synthetic data only. This text is not a review verdict or acceptance.

## What this slice is

A local, synthetic **evaluation** of a semantic-search candidate over exactly two libraries: document excerpts
(extracted text) and Memory. It defines, before any code, what "works" means (relevance in French, Spanish and
English, no match, ranking, top-k, scope leakage, stale data) and measures a deterministic stub against a
literal baseline over an ephemeral in-memory fixture index. The measurable criteria are in the contract,
[semantic search evaluation](../../docs/SEMANTIC_SEARCH_EVALUATION.md).

It is not a search feature. Nothing in the running product changes.

## Requirements

- R1. The contract defines the criteria (relevance, literal comparison, no-match, ranking, top-k, scope
  leakage, stale data, determinism, no egress) with pass conditions fixed before the evaluation code.
- R2. The index is ephemeral and in memory, built from synthetic fixtures only. Nothing is written to disk or a
  database; no model is downloaded or called; the process makes no network call.
- R3. Authorization comes first. For one actor, the candidate set is filtered by the existing identity and scope
  rules (granted scopes; Memory: owner or shared scope, `technical_admin` never; documents: one granted
  document scope, owner or `household_shared`; active only; Memory not past expiry) **before** anything is
  embedded or scored. Text of a record outside the candidate set is never given to the stub, never scored and
  never appears in a result or in the report.
- R4. Results carry the record id, library, rank, score and the record's own title and excerpt, nothing else.
  Ranking is score descending, ties by id. `top_k` is an integer from 1 to 10 (default 5); anything else is
  refused. A result list for `k` is the first `k` entries of the list for any larger `k`.
- R5. A requested scope the actor does not hold (or that a library does not allow) is refused with no data.
- R6. A literal baseline approximates the shipped literal search (case-folded substring of the whole query over
  title, kind and content, no accent folding) over the same authorized candidates. Memory uses the same Python
  `casefold` as the product. For documents it is a fixture approximation: the product uses the SQL `icontains`
  predicate and Python `casefold` differs from it for some characters (e.g. `ß`); that was not measured on
  PostgreSQL. The comparison is claimed only for the curated fixtures.
- R3a. Authorization is checked per actor: the embedder is tracked by actor and probe query, and embedding the
  text of a record that actor may not read fails E6, even if another actor may read it. A failed report carries
  no unauthorized hit id, title or excerpt, in canonical or rendered form (only actor, query index and rank).
- R7. The report states per-case and aggregate results, which criteria passed, where the baseline beats the
  stub, and the limitations of a deterministic stub. It claims nothing about a real embedding model.
- R8. The evaluation and its negative tests run in the normal non-integration backend test run
  (`make check`). A parity test compares the evaluation's authorization rules with the real SQL predicates of
  `memory.visible` and `documents.visible` on a SQLite database.

## Clarifications

These are the engineer's readings of the slice brief, not owner answers.

- "Deterministic stub" is a hand-written concept lexicon (French, Spanish, English word forms mapped to concept
  ids) with cosine similarity over concept counts. It stands in for an embedding model only to exercise the
  contract; it has no generalization, so its scores say nothing about how a real model would rank.
- "Document excerpts" are the extracted text (`content_text`) of document records, as the existing literal
  search reads it. No PDF, original bytes or archive access.
- A blank query returns nothing in this contract. The literal listing returns everything for a blank query;
  semantic ranking has no query to rank by, so the baseline is held to the same rule for a fair comparison.
- The fixtures include records that the stub would match perfectly but that the actor may not read. Passing
  means those are absent and their text was never scored.
- A forgotten record in the fixtures deliberately keeps leftover text, to prove the state filter works rather
  than relying on the database having erased the text.
- Review correction (PR #140 findings E8, E6, R6): the cross-seed test runs children without `-I` (which
  ignores `PYTHONHASHSEED`) and checks the seeds had an effect; E6 is per actor; the document baseline is
  described as an approximation. These are the engineer's readings of review comments, not owner decisions.
- The pure authorization rules are a restatement of the SQL predicates for fixtures, not a second authority.
  The parity test is what keeps them honest; the real routes stay the authority.

## Out of scope

Persistent index, migration, database grants, pgvector, any live model download or call, real data, any real
service, new public API or route, frontend user mode, other libraries (Work notes, finance, calendar and so
on), deployment, later-version work. No effects, verification or acceptance is claimed.

No migration or database grant is needed for this slice. A later persistent index would need one, and that
**awaits owner approval** together with its own design; nothing here prepares or presumes it.

## Open questions (not answered by the owner)

1. Which embedding model, if any, is the real candidate, and under which licence and resource review?
2. What persistent index design (storage, refresh, deletion on forget, backup/restore behavior) and what
   migration and grants does it need? Both await owner approval.
3. Are the pass thresholds here (all fixture cases exact) the right bar for a real model on real-sized data,
   or only for the contract test?
4. Should a blank semantic query stay empty, or fall back to the literal listing in the product?
5. Should a user-visible semantic mode exist at all, or only ranking behind the existing literal Search records
   view?
6. Which library comes after documents and Memory?
7. Is French, Spanish and English the complete language set for the evaluation?
