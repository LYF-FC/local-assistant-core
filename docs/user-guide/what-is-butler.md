# What Butler is

Butler is an assistant for a household. It runs on your own computer. You open it
in a web browser.

It helps you keep track of:

- documents, such as invoices you receive;
- tasks, reminders and repeating chores;
- a day view of calendar entries and what is due;
- things you want it to remember.

Butler is not a chatbot. Today it does not write answers, make decisions, pay
bills or send messages.

## The principles

### It stays on your computer

Your records are stored on the computer that runs Butler. Butler does not connect
to your mailbox, your calendar account, your phone or an online AI service. It
never switches to an online AI service by itself.

See [What leaves my computer?](faq.md#what-leaves-my-computer) for the details
and the limits.

### You check, then you approve

Text read from a document is only a suggestion until you compare it with the
original. Then you say you reviewed it.

Each step asks for its own yes:

- reviewing a document does not confirm the invoice details;
- confirming the details does not approve where to file it;
- approving a filing plan does not file anything.

Words inside a document or email are never treated as orders to Butler.

### Unknown stays Unknown

If you cannot read a value, leave it **Unknown**. Butler never turns Unknown into
zero, "unpaid" or "no invoice". A missing date is not a guess. An empty calendar
view is not proof of a free day.

### It says when it does not know

If something could not be checked, Butler says so. "Unavailable" does not mean
"nothing there". "Pending" does not mean "failed". "Delivered" means a reminder is
waiting inside Butler, not that anyone has read it.

### The basics do not need AI

Tasks, reminders, documents and search work without any AI model.

### History is kept, until you ask to forget

Most changes create a new version, and you can look back. **Forget** removes the
content from Butler. It cannot reach copies you downloaded or older backups.

## What is only pretend today

Some parts are stand-ins for testing. They are **not** real connections.

| Part | What it really is |
|---|---|
| Filing an invoice | A record in a test list: name, place, size and a fingerprint of the file. No file is copied and no real folder exists. |
| Calendar | Calendar data pasted in by hand, or a made-up test source. No calendar account is connected. |
| Email | A saved email file that you upload yourself. No mailbox is connected. |
| Answers to questions | Quotes from your documents. No AI model is on by default. The test setup uses a fixed script that imitates one. |
| Work Companion | A practice area with sample notes only. |

## Safety limit you should know

Butler reads PDF files with local software. The protection around that software
has **not been verified**. A badly made PDF could be a risk. Do not treat opening
a PDF in Butler as safe.

## Not available yet

None of these works today. This list gives no dates and makes no promise.

- Connecting your mailbox, so mail arrives by itself.
- Connecting a real calendar account, or writing events to it.
- Alerts by phone, email or text message.
- Filing into a real folder or network storage.
- A screen to approve or refuse approval requests.
- Chat, summaries or free-text answers from an AI model.
- Voice.
- A phone app, or access from outside the computer that runs Butler.
- Creating accounts or resetting a password from the screen.
- Automatic backups.
- Emails in web (HTML) format, several attachments, photos or handwriting.
- The screens in other languages.

The wider plans for the project are listed in the
[roadmap](../../ROADMAP.md). A plan is not a feature.
