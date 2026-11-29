# Questions and answers

## General

### Can I use Butler with my real papers now?

No. Butler is not released. Use made-up information only.

### Does Butler think or decide for me?

No. It stores, shows, reminds and quotes. You review and decide.

### Does Butler pay invoices or send messages?

No. It cannot pay, transfer, send mail or sign anything.

### Which languages work?

The screens are in English. You can ask questions in English, French or Spanish,
but quotes are not translated. Scan reading (OCR) covers those three languages.

## Privacy

### What leaves my computer?

With the setup described here, Butler sends none of your records to an outside
service. It has no connection to a mailbox, calendar account, phone, bank, cloud
storage or online AI.

Know the limits of that statement:

- Installing or updating Butler downloads software from the internet.
- Files you download from Butler are outside its control. If your computer copies
  your Downloads folder to a cloud service, those files go there.
- Your browser and computer have their own behaviour, which Butler does not
  control.
- If someone later turns on an AI model, Butler is built to accept only one that
  runs on your own computer. No model is included.

### Who can see my records?

See [Shared and private](getting-started.md#shared-and-private). On screen, private
records are shown only to their creator. A person with full control of the computer
or its database could still read them.

### Is my data encrypted?

The connection between browser and Butler uses HTTPS. Butler does not promise that
the stored records are encrypted. Ask the person who manages the computer to turn
on disk encryption and to lock the computer.

### Does Butler keep a log?

Yes. It records who did what and when, for accountability. The log is designed not
to hold your passwords, questions or document text.

### If I press Forget, is it gone?

It is removed from Butler's live records, including history. It is **not** removed
from files you downloaded or from older backups. Some small traces remain, such as
a note that something existed, and for imported emails a fingerprint that stops the
same file being imported again.

## When something is offline

Butler has a main part and some helpers. If a helper stops, the rest keeps working.

| What is off | What you see | What still works |
|---|---|---|
| The whole of Butler, or the computer sleeps | Page does not load, or **Unavailable** | Nothing until it runs again. Saved records remain |
| Reminder helper | Reminders stay **scheduled** | Everything else. Late reminders are delivered when it runs again |
| Routine helper | No new repeating tasks | Manual tasks. Only the latest missed task (under 24 hours old) is created |
| PDF reader | **Extraction unavailable** | The original is kept |
| Answer selector (if set up) | **Local model unavailable** | Quotes, search, documents, tasks |
| Filing destination (test) | **Pending** or **Unknown** | Everything else. It waits and checks before writing again |
| Calendar source | **stale** or **unavailable**, last good time | Last known events, which may be out of date |

Nothing in this list means you have a free day, a paid bill or a lost file.

A destination that can be asked but fails to save three times ends as **Failed**,
even if it was only unreachable. To try again, change and approve the plan once it
is back.

### Does Butler work without the internet?

The everyday screens need no outside service. Installing and updating need the
internet.

## Errors and recovery

### I cannot sign in

- Check the username and password.
- **Too many attempts. Try again later.**: wait 15 minutes.
- Forgotten password: there is no reset button. Ask the person who manages Butler;
  they can set a new one.

### The browser warns about the address

Do not click past it. Ask the person who manages Butler. A certificate may need to
be installed once.

### "Sign-in required" or I was signed out

Your session ended. Sign in again.

### "The document changed or a library limit was reached. Your draft is kept…"

Someone (or another tab) changed it, or you reached a limit. Copy anything you
need, press **Discard draft and reload**, then try again.

### "…Reload before repeating a change"

Butler does not know if your change was saved. Reload and **look first**. Then
repeat only if it is missing.

### A screen went empty

Many screens clear after about a minute or when you leave the tab. Refresh.

### My reminder did not arrive

Check, in this order:

1. Are reminders switched on in **My reminder preferences**?
2. Is it quiet hours, or past your daily limit?
3. Is the time zone right?
4. Did you refresh **My reminders**?
5. Is the reminder helper running? Ask the person who manages Butler.

### My question found nothing

The document must be **reviewed** and in the same scope. Try words that appear in
it.

### The numbers from a scan are wrong or missing

This happens. Scan reading is uncertain and can drop a whole line without warning.
Trust the original. Leave doubtful fields **Unknown**.

### I imported the same email twice

Nothing is doubled if the file is exactly the same. A forwarded copy that differs
becomes a separate document.

### I forgot something by mistake

There is no undo. Only a backup made by the person who manages Butler could hold
it.

### Does Butler back itself up?

**No.** Butler sets up no automatic backup. A copy made with **Archive originals**
is not a backup. See [Backup and recovery](../BACKUP_RESTORE.md) (technical).

### The computer restarted

Saved records stay. Start Butler and its helpers again, sign in, and check anything
that was waiting. Recovery after losing or replacing the computer has not been
shown to work for a household; do not rely on it.

## Getting help

Ask the person who manages your Butler. Tell them the screen, the button you
pressed, the exact message and the time. Never send passwords, and do not post real
documents or screenshots of them in public.
