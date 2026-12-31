# Speak to the childcare journal with one press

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
