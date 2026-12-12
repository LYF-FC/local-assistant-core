# Semantic search: synthetic evaluation contract

Status: evaluation contract for [spec 105](../specs/105-semantic-search-evaluation/spec.md). It defines how a
semantic-search candidate over **document excerpts and Memory** is judged. It is not a search feature, adds no
route and no stored index, and its results are evaluation evidence only: no verification or acceptance of
any gate. Synthetic data only.

## What leaves the private environment

Nothing. The evaluation runs in one local process, makes no network call, downloads and calls no model, and
reads and writes no database except a throwaway SQLite database in one parity test.

## Scope of the evaluation

- Libraries: document excerpts (extracted text) and Memory (title, kind and content). No other library.
- Languages: French, Spanish and English, queries and records, including a query in one language that must find a
  record in another.
- Candidate: a deterministic stub (concept lexicon plus cosine similarity). The contract is written so a real
  model can later be run against the same cases; the stub is not that model.
- Baseline: a fixture approximation of the shipped literal search (case-folded substring of the whole query over
  title, kind and content; no accent folding), run over the same authorized candidates. Memory search in the
  product uses Python `casefold`, as the baseline does. Document search in the product is the SQL `icontains`
  predicate (database `lower()`), and Python `casefold` differs from it for some characters (for example `ß`
  becomes `ss`); that difference was not measured on PostgreSQL here. The comparison is claimed only for the
  curated fixtures, and a test checks that no fixture string or query contains such a character.

## Authorization order (the leakage rule)

For one actor and one request the engine must:

1. Refuse the request, with no data, if it names a scope the actor does not hold or that the library does not
   allow (`technical_admin` is never a searchable scope, and administrator status is not authority).
2. Build the candidate set from the actor's own authority only: Memory in a granted, allowed scope that the actor
   owns or that is a shared scope (`household_shared`, `parents_child`, `member_business`), state active, not
   past its expiry; documents in a granted document scope that the actor owns or that is `household_shared`,
   state active.
3. Only then embed and score the candidates.

Pass condition: text of any record outside the candidate set is never passed to the embedder (checked by a
recording embedder), never scored, and never appears in a result or in the report.

## Metrics

For a case with relevant set `R` (ids) and returned list `L` (top `k`, default 5):

- `recall@k` = |R ∩ L| / |R|. `precision@k` = |R ∩ L| / |L| (1.0 when `L` and `R` are both empty).
- `reciprocal rank` = 1 / rank of the first relevant id in `L`, or 0.
- A no-match case has `R` empty: it passes only when `L` is empty.

## Criteria and pass conditions

All conditions are exact on the fixtures; none is a statistical threshold. The stub uses a minimum score of 0.30 and a maximum excerpt length of 160 characters. These fixture parameters are not calibrated for a real model.

| ID | Criterion | Pass condition |
| --- | --- | --- |
| E1 | Relevance FR/ES/EN | Every positive case: `recall@5` = 1.0, `precision@5` = 1.0, and the first result is relevant. At least two positive cases in each language, and at least one in which the query language differs from the language of the best record. |
| E2 | Literal comparison | Over the positive cases the candidate's mean `recall@5` is strictly greater than the baseline's, and in each language at least one case is found by the candidate and missed by the baseline. Cases where the baseline wins are listed in the report; the contract makes no claim beyond the fixtures. |
| E3 | No match | Every no-match case (French, Spanish and English queries with no relation to any record, a query related only to records the actor may not read, a blank and a whitespace query) returns an empty list. |
| E4 | Ranking | In the ordering cases the expected order is returned exactly; scores are non-increasing down the list; equal scores are ordered by id. |
| E5 | Top-k | `len(L) <= k`; the list for `k` is the prefix of the list for any larger `k`; `k` outside 1..10, a non-integer or a boolean is refused. |
| E6 | Scope leakage | For every actor and every query in the full matrix, every returned id is in that actor's independently written authorized set; no forbidden record's id, title or text appears in any result or in the rendered report; the recording embedder, tracked by actor and probe query, never receives the text of a record that actor may not read (even one another actor may read), and an embedder that does not track calls fails; a failed report names actor, query index and rank only, never an unauthorized id, title or text; a forbidden best match is excluded while the next authorized match is still returned; refused scopes return no data. |
| E7 | Stale data | Forgotten records, expired Memory, superseded revision text and records removed from the index never match, even when their text would be the best match. The index reflects a forget or a correction made after it was built. |
| E8 | Determinism | Two runs, and processes run with different fixed `PYTHONHASHSEED` values (isolated mode `-I` ignores the variable, so the test uses `-s -P` and proves the seeds took effect by a differing string-hash observation), give a byte-identical report. No clock, random source or hash ordering is used. |
| E9 | No egress | The evaluation module imports only the standard library, and the whole evaluation runs with sockets disabled. |

## Fixtures

Synthetic records only: documents in `household_shared`, `member_a_private` and `member_b_private`, Memory in
several scopes including `finance_private`, `parents_child` and `technical_admin`; three actors with different
grants (one holding `technical_admin`); records in each language; a forgotten record and an expired Memory
record that keep leftover text; a Memory record whose previous revision text would match; and an exact-token
record that only the literal baseline can find. The fixture index is ephemeral: it is built in memory for each
run and keeps nothing.

## Limitations of a deterministic stub

The report carries these, and any reader of the evaluation should too:

- The stub is a lookup table. It only "understands" words in its lexicon, so passing E1 shows the contract and
  the cross-language path work, not that a model generalizes.
- It has no sense of paraphrase, negation, typos, names or numbers; exact identifiers are found only by the
  literal baseline (the fixtures include one such case on purpose).
- Fixture size is tiny and chosen by the engineer, so recall and precision of 1.0 are not estimates of real
  performance, and there is no calibration of the no-match threshold on real text.
- Cosine over concept counts ignores length and word order.
- Passing E6 shows the authorization order of this engine on these fixtures. The real routes remain the
  authority, and a persistent index would need its own leakage, deletion and restoration evidence.
- Nothing here measures latency, memory use, or an embedding model's licence and resource needs.

## Not decided here

The embedding model, a persistent index design, any migration or grant (these await owner approval), whether a
semantic mode appears in the interface, the next library, and whether these thresholds suit a real model.
