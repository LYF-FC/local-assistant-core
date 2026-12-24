# Spec 123: document-first evidence for cited answers

Replaces the selection part of [spec 115](../115-bounded-document-passage-retrieval/spec.md). Gate 3, CORE-10. Synthetic data only. No activation, model choice, migration, grant or deployment. This document claims no gate acceptance.

## Problem

Spec 115 offered windows of four lines that start at a matching word, each judged alone. On a small synthetic library (an EDF bill, a water bill, a lease) the question "Quel est le montant total de la facture EDF ?" offered the header of the EDF bill **without its total**, followed by the water bill **with** its total. "Combien je dois payer à EDF ?" offered nothing. Three causes:

1. The supplier's name and the amount are rarely within four lines of each other, and nothing tied a passage to the document it came from.
2. Words such as `je`, `mon`, `my`, `with` and the elisions `d'` and `l'` counted as search terms, so they used up the required number of matches.
3. The model received the lines without the title of their document, so it could not tell one supplier's total from another's.

A better model cannot repair evidence it never receives.

## What changes

1. **Documents are ranked first**, on their text and their label (title and file name). A word counts more the fewer documents contain it; label matches and words found close together add to the score. A document must hold enough of the question (the spec 115 table, applied to the document), and one scoring under half of the best is not offered.
2. **Matching vocabulary.** Function words of the three languages and single letters are dropped. A small fixed household vocabulary (bill, lease, notice, insurance and so on) links synonyms and translations; a linked word counts for less than the word itself. It is used for matching only: a quotation is always the original text.
3. **A short document is offered whole** (up to 400 lines) when it fits. Otherwise up to three best places are offered with the largest context that fits (40, 12, 4 or 0 lines each side). At most five documents and eight parts. With several documents, the best one may use 60 % of the budget.
4. **Evidence budget**: 16,384 bytes by default and at most (was 8,192), metadata included. Quotations released as the answer stay at 8 KiB and five ranges. Transport input 32 KiB, relay request 80 KiB and relay sources 32 KiB follow from it.
5. **What the model sees**: each source also carries its document's title (at most 160 characters, as data), and each line its own number. The answers instruction tells it to abstain when no source is about the named company, person, place or period, and to report a conflict when several documents give different answers. The invoice task's request is unchanged byte for byte.
6. **A cut prompt is not an answer.** The runtime silently drops the start of a prompt that exceeds its context. When the reported prompt size leaves no room for the reply, the result is `unavailable`.
7. **The response reports** `retrieval.ambiguous` (another document fits about equally well) and `retrieval.unmatched` (positions of the question words that no reviewed document in the scope contains). The screen shows both, taking the words from the question the user still has in front of them. The response never repeats the question: the existing isolation test refuses any response that contains a word from a withheld document. `unmatched` is not audited; `ambiguous` is.

## What does not change

Route, statuses, authorization, candidate query, scopes, row locks and the rebuild-and-compare after ranking, session checks, audit before release, citation validation, one generation at a time, deadlines, the model pin, defaults (disabled) and every migration and grant. No index, embedding, or stored question.

## Acceptance

- `test_answer_retrieval_quality.py` is a merge gate: 41 synthetic household questions in French, English and Spanish over 13 documents must put the right document first and offer the lines that hold the answer; two questions with no answer must offer nothing.
- A second list of 16 questions was not used for tuning and must reach its lines at least 14 times.
- Route tests cover the reported defect, whole documents, long documents, unmatched words absent from the audit, byte budgets, drift between ranking and locking, and hostile text.

## Clarification: title and text

The first trial of #170 on the real Qwen4 failed: "Cual es el importe total de la factura Sol Norte?" returned insufficient, where base `423f0ec` answered it, with the same evidence digest, in two runs each. The answers instruction made the model judge a source by its document title; the trial title is generic and the company is only in the text, and real files often have generic titles. The instruction now says to use sources about what the question asks about, judged from the title and the text together, and to return insufficient only when a named company, person, place or period appears in no source title or text. The invoice instruction is unchanged. No migration or grant is involved.

## Known limits

- The corpus, the questions and the vocabulary have the same author. The gate prevents regressions; it does not measure quality on real family documents. That needs the owner's own questions on the Mini.
- Matching is still by words. The held-out list misses "washing machine" for "lave-linge". Local semantic search is a later slice.
- Several bills from one supplier are reported as ambiguous unless the question names a period found in the text or title.

## Open questions for the owner

The slice brief came from the slice planner under standing delegation; the owner has answered none of the questions below.

1. Is showing the unmatched words of a question on screen wanted?
2. The answer latency with up to 16 KB of evidence must be measured on the Mini with the pinned model before activation.
