# Spec 148: log without opening Butler first

**Status:** step A is built on a branch, 31 December 2026, with synthetic evidence only; the Shortcut itself was not tried on a phone. Step B is built on a branch, off by default, with synthetic evidence only. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

Two steps. The first needs no new access. The second was approved in purpose on 31 December 2026; **its migration, its grant and the route that accepts a phone's key are each shown to the owner on the exact change before the merge.**

## Step A: one press to speak

- **R1** An iPhone Shortcut, started by Siri, the Action button or an icon, listens, turns the speech into text on the phone and opens Butler with that text in the box, already being read.
- **R2** The text travels in the part of the address after `#`, which the browser does not send to any server. Butler reads it once and removes it from the address at once.
- **R3** The parent checks and saves as usual. If they are not signed in, Butler asks for that first and keeps the text only in the open page. Signing in through Synology leaves the page, so the text is then lost and has to be said again.
- **R4** Butler never saves only because it was opened by an address, also not with spec 145: another page could open that address too.
- **R5** `docs/` holds the steps to build the Shortcut. Butler offers no Shortcut file to download. See [the steps](../../docs/CHILDCARE_SHORTCUT.md).
- **R5c** At most 1,000 characters fit. When more was said, Butler says so, puts the first part in the box and does not read it by itself.
- **R5b** If Butler is already open with text in the box, the new text is added on a new line and never replaces it.

Limit: the Shortcut opens Safari, not the Home Screen icon, so Safari needs its own approved sign-in.

## Step B: speak and put the phone away

- **R6** The Shortcut sends the text to Butler and says "Noted, to check". Nothing opens.
- **R7** The text waits in a list "To check" that both parents see. It is not an entry until a parent saves it. The time is when it was said.
- **R8** Each phone has its own key, made in Butler and shown once. The key can only add a text to that list. It cannot read, save, change or list anything.
- **R9** A lost phone: one tap in Butler ends its key. At most 60 texts a day for each key.
- **R10** A text nobody checked is shown for 7 days, then its words are removed, with a line that says how many were removed. This happens when the list is opened or a phone sends the next note.
- **R11** A note is read as of the moment it was said. It always goes through the review, also with spec 145.
- **R12** The same words from the same phone within two minutes are one note, so a repeated send adds nothing.
- **R13** Either parent can end any key of the journal. A key also stops when its parent is no longer a member, and in a restored database: it carries the stamp of spec 143, so an old backup cannot bring an ended key back.
- **R14** Once a note was saved or removed, its words are gone. Notes that wait are in the journal's export. Keys never are. Both go with a full erase.

### What is new, to be shown to the owner before the merge

| New | What it allows |
|---|---|
| Two tables: `care_capture_keys`, `care_captures` (migration 0065) | One key for each phone, kept as a hash. The texts that wait. |
| Rights of the application | Read and add rows; end a key; close a text. The database itself refuses to change a text, to reopen it or to revive a key. No deleting. |
| One route, `POST /api/v1/care/note` | The only one that takes a key instead of a sign-in. It adds a text and answers with a fixed sentence. |
| A switch, `BUTLER_CHILDCARE_CAPTURE_ENABLED` | Off by default. Without it none of these routes exist. |

No new outbound access.

## Why a list and not the journal

A key in a Shortcut is weaker than a sign-in. If it leaks, someone can add a line to check and nothing else.

## Proof

Address handling with hostile text; the text is gone from the address and the history entry; Step B: every other route refuses the key; repeated sending gives one text; a revoked member's key stops at once.
