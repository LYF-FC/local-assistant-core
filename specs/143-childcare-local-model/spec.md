# Spec 143: a local model reads the childcare journal, and the owner chooses it in the settings

Requested by the owner on 31 December 2026: include a local model in how childcare text becomes entries, and an easy way to switch it in the settings, with every current model shown and new ones once they are added.

**Status:** branch engineering on synthetic data. Off by default. Merging and activation each need the owner's yes. The host access below is new and is part of that approval.

## Why

Capture reads text with keyword rules. They are fast and predictable, and they miss ordinary ways of speaking. On 45 invented sentences in three languages they handled 27 as they should, asked about 16 more and got 2 wrong (`scripts/childcare-model-check.py`). "Lunch: carrots and chicken" was offered as ready to save without its foods.

## What a parent sees

- **R1** The parent writes or dictates as before and presses "Review entries". A local model reads the text into separate entries. The parent checks and saves them as before. Nothing is saved by the model.
- **R2** A line says what read the text, or why the simple rules did.
- **R3** The parent never waits more than about 25 seconds. "Don't wait" gives the rules' reading at once. Without a chosen model, or when it is slow, busy, off or wrong, the rules answer.

## What the owner sees

- **R4** "AI model settings" lists the models as Ollama has them at that moment: name, size, whether it is in memory. A model added with `ollama pull` appears after "Reload the list". No name is written in the code or the configuration.
- **R5** "Use" switches at once, without a restart. "Test" reads three invented sentences with a model that is not chosen yet, and says how many were right and how long they took. "No AI, simple rules only" is always a choice.
- **R6** The choice is a name and an exact version. If that model is updated or removed, it is not used until the owner chooses again.
- **R7** Only a technical administrator sees, tests or changes this. Each action leaves an audit row with the model's name.

## How the model is kept honest

- **R8** The model's quote must be the parent's own words. An event without one is dropped.
- **R9** The rules read each quote again. What they read stands: a different number from the model becomes a question and never a value.
- **R9b** A kind without any detail in the parent's words (a mood, a symptom, a temperature) is asked, not saved.
- **R10** A food, a name or a product counts only if it is written in the quote. An amount that only the model read is asked. In a medicine or a temperature that is always so.
- **R11** What may not have happened (refused, planned, a question, doubtful) is never ready to save, whether the model or the rules noticed.
- **R12** The model's time only answers a question the rules have, or raises one. "At 10" said at 14:30 is 10:00 when both agree. At 23:00 it is asked.
- **R13** Words that no event quotes are read by the rules and shown. A kind the rules are sure of and the model left out is asked.

## Privacy and access

- **R14** Only models on this computer are listed or used. A model with a remote host, a `cloud` tag or no size is refused at listing, at choosing and before each reading.
- **R15** A separate relay is the only way to the host, at one fixed address. It writes the prompt itself and accepts only a text, a local time and a model from the list, for one of two fixed tasks: reading entries, or reading a question (spec 144). It has no download, delete or general chat. The API stays on internal networks.
- **R16** The text and the answer are not stored or logged. The audit says which model read and how long it took.
- **R17** Access to the journal is checked before the text leaves the API and again before the result is shown. No transaction is open in between.
- **R18** The choice is kept in the relay's own volume. It is not in the database backup.
- **R18b** After a restore the rules read until the owner chooses again, also when the relay's volume was not touched. Each choice carries a stamp of the database it was made with: PostgreSQL's own numbers for the installation, the database and two of its tables, hashed. A dump does not carry them, so a restored database has another stamp and the relay refuses. Rebuilding those tables also asks for a new choice; that is the safe side. Limit: a copy of PostgreSQL's files, which is not a supported backup here, keeps the numbers.
- **R18c** Each change has its own number. When the answer to a change is lost, Butler asks the relay what became of that number. Asking also ends it: a change that was not made by then is refused if it arrives later, so "not changed" stays true. If the same choice is in use but this change did not make it, the page shows what is in use and the audit says "in force", not "chosen". If the relay cannot be asked, Butler says that it does not know, never "not changed".

**No migration, grant or role.** New: one host-facing network for the relay, one volume, one switch.

## The rules alone also improve

- **R19** A meal followed by its foods is read ("lunch: carrots and chicken"). Words beside a meal that are not read as food are shown, not dropped.
- **R20** A bare hour ("at 10") offers the times it can mean today.

## Limits

- **Measurement on 31 December 2026, on the Mac mini, with R9b (`beb64bf`):** 45 invented sentences, each read twice.

  | Reader | Right | Asked | Wrong | Typical time |
  |---|---|---|---|---|
  | Rules (read once) | 27 of 45 | 16 of 45 | 2 of 45 | at once |
  | Qwen4 35B | 60 of 90 | 30 of 90 | 0 of 90 | 2.0 s |
  | qwen3.5:4b | 56 of 90 | 32 of 90 | 2 of 90 | 1.1 s |

  Qwen4 35B is the candidate: a few more right than the rules, and none wrong. It is a small sample of invented sentences. gpt-oss:20b did no better than the rules before R9b and was not measured again. Choosing a model and switching it on stay the owner's decisions.
- The model and the rules can both misread the same words. The parent's check stays the last one.
- The model must be able to answer in JSON. One that always reasons first will usually be too slow; the settings say so.
- Trying a second large model can push the first out of memory.
- Document answers and invoice drafts keep their own fixed models. Bringing them into the same settings is a later slice.
