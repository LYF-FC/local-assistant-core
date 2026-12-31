# Speak to the childcare journal with one press

There are two Shortcuts. The first opens Butler. The second, [further down](#speak-and-put-the-phone-away), does not.

One iPhone Shortcut listens, opens Butler with what you said, and Butler reads it. **You still check and save.** Specification: [148, step A](../specs/148-childcare-capture-anywhere/spec.md).

Not yet tried on a real phone. Names of actions can differ a little between iOS versions.

## Before you start

Sign in to Butler once **in Safari** on this phone. The Shortcut opens Safari, not the Home Screen icon.

## Make the Shortcut

1. Open **Shortcuts** and tap **+**.
2. Add **Dictate Text**. Choose the language you speak and stop listening **After Pause**.
3. Add **URL Encode**. Its input is *Dictated Text*.
4. Add **URL** and type Butler's address, then `/#say=`, then insert *URL Encoded Text*. For example `https://butler.example/#say=` followed by the variable.
5. Add **Open URLs**.
6. Name it "Butler note".

Start it by saying "Hey Siri, Butler note", with the Action button, or from an icon.

## Good to know

- Butler never saves on its own when it was opened this way, also when "Save at once" is on.
- The text comes after `#`, which Safari does not send to any server. Butler removes it from the address at once.
- If Butler asks you to sign in through Synology, the text is lost. Sign in and say it again.
- Dictation is Apple's. Whether it stays on the phone depends on the language and the iPhone.
- At most 1,000 characters fit. If you said more, Butler tells you that the end is missing and waits for you before it reads.

## Speak and put the phone away

You speak, the phone says "Noted, to check", and nothing opens. The note waits in the list **To check** that both parents see. It is no entry until one of you checks and saves it. Specification: [148, step B](../specs/148-childcare-capture-anywhere/spec.md).

**Off until the owner switches it on.** Not yet tried on a real phone.

1. In the childcare journal, open **Speak without opening Butler**, name the phone and press **Make a key**. Copy the key at once: it is shown only then.
2. In **Shortcuts**, tap **+** and add **Dictate Text**, stopping **After Pause**.
3. Add **Get Contents of URL** with Butler's address and `/api/v1/care/note`. Open its details:
   - Method: **POST**
   - Header: `Authorization`, with the value `Bearer ` followed by the key
   - Request Body: **JSON**, one text field named `text` with *Dictated Text*
4. Add **Get Dictionary Value** for `said`, then **Speak Text**.

Good to know:

- The key can only add a note. It cannot read, save or change anything.
- **Lost phone:** either parent ends its key in the same place. It stops at once.
- Do not share this Shortcut: the key is inside it. If iCloud syncs your Shortcuts, the key is in your iCloud too.
- A phone can send 60 notes in 24 hours. A note nobody checked for 7 days is removed, and Butler says how many.
- After a backup is restored, every phone needs a new key.
- A correction ("no, it was 150") does not work this way: open Butler for that.
