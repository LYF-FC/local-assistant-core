# Spec 148: log without opening Butler first

**Status:** step A is built on a branch, 31 December 2026, with synthetic evidence only; the Shortcut itself was not tried on a phone. Step B is a design. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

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
- **R10** A text nobody checked is shown for 7 days, then removed, with a line that says how many were removed.

## Why a list and not the journal

A key in a Shortcut is weaker than a sign-in. If it leaks, someone can add a line to check and nothing else.

## Proof

Address handling with hostile text; the text is gone from the address and the history entry; Step B: every other route refuses the key; repeated sending gives one text; a revoked member's key stops at once.
