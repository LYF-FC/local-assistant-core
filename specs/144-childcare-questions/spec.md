# Spec 144: ask the childcare journal a question

**Status:** branch engineering on synthetic data, 31 December 2026. Not merged. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

**Approval needed to build:** none beyond spec 143's relay. No migration, grant or role.

## What the parent sees

- **R1** The box that takes entries also takes questions, typed or dictated, in English, French or Spanish: "When was the last Doliprane?", "How much milk today?", "How did he sleep this week?", "Has he had pear?".
- **R2** The answer is one or two sentences, with the entries it comes from below. A tap opens each entry.
- **R3** The answer says its period and how many entries it used. When nothing is recorded it says "Nothing recorded", never "no" or "zero".
- **R4** A question never creates an entry. A text that ends with a question mark or starts like a question is answered; one tap says that it was an entry after all.

## How it works

- **R5** The local model only turns the question into one of a fixed set of requests: last, first, count, total, list, usual value or "ever", with a kind, a name and a period. It never sees the journal and never writes the answer.
- **R5b** What the parent said stands over the model: how much, how many, first or last, the period, the kind of entry, its kind and the medicine. A question about two things ("bottles and diapers", "kiwi or mango") is not reduced to one of them. If the model names something else, or the parent named a time Butler cannot look up ("since Monday", "this morning"), the answer is R8 and never another question's answer.
- **R6** Code works out the answer from the saved entries and writes the sentence from a template. The same question on the same entries always gives the same answer.
- **R7** A name must be in the question. A brand and its substance count as the same medicine, as in spec 129. A food or product is found only under the name it was written with: "pear" does not find "poire", so the answer says "nothing recorded under the name", never "never".
- **R7b** The last dose of a medicine always says when a later one may exist: an entry without a time or without a name.
- **R7c** At most 4,000 entries of the asked kind are read. When older ones exist, "first" and "nothing recorded" are said only from the day that was read, and every such answer says that it is partial, also when only entries of the same moment could be missing.
- **R8** A request outside the set gets "I can't answer that yet", with three examples.
- **R9** Word rules answer the common questions at once, without the model. They answer only when they understood every word. The others go to the model, or get R8.

## Never

- **R10** No advice. "Can I give another Doliprane?" shows the last dose, and the next possible time only from the instruction a parent wrote (spec 140). It never says yes or no.
- **R11** No cause, score, or comparison with other children.

## Access

The same check as the timeline: active members of the journal only. The question and the answer are not stored. The audit says that a question was asked, not which.

## Build

- `care_model_relay.py`: one more fixed request, `/ask`, with its own schema and prompt.
- `care_questions.py`: pure; the requests, the calculations and the sentences.
- `POST /api/v1/care/ask`; the shared box in `CarePanel.tsx`.

## Proof

Invented questions in three languages with known answers. How well a real model reads the others is not measured yet. Clock changes, midnight, voided and corrected entries, unknown times, strangers refused, PostgreSQL with the restricted role, a browser test on a phone screen.
