# Documents, email and invoices

Open **Documents**. First choose the **Document scope** (shared or private).

## Limits

| What | Limit |
|---|---|
| File types | `.txt`, `.md`, `.pdf` |
| File size | 128 KiB (about 130,000 bytes) |
| Text read from a PDF | 12 pages and 32,000 characters |
| Reading a scan (OCR) | 2 pages; English, French and Spanish |
| Saved email file | 256 KiB, with exactly one attachment |
| Your active documents | 64 |
| Versions of one document | 50 |

These limits are small. Many real files are bigger.

## Add a document

1. Press **Upload document**.
2. Fill in **Document title** and **Document source** (where it came from).
3. Choose the **Original file**.
4. Press **Save document**.

The new document is **Unreviewed**.

## Add a forwarded email

Butler does not read your mailbox. You save the email as an `.eml` file and upload
it. The email needs exactly one attachment, either a PDF or a plain text file.

1. Press **Import forwarded email…**.
2. Fill in **Email document title**.
3. Choose the **Forwarded email file**.
4. Press **Import email attachment**.
5. Press **Open imported document**.

If you upload exactly the same email file again, Butler says **Exact email already
imported**. It keeps one document, with its title and review.

Who sent the email is not checked. Do not trust it because Butler holds it.

To see the original email details, open the document and press **Load original
email provenance**. Only the person who imported it can do this.

## PDF files: what Butler could read

A label says what Butler could read from a PDF. After a new reading, check the
**PDF text extraction** section of the open document.

| Label | Meaning | What to do |
|---|---|---|
| **Text extracted** | Text was read | Compare it with the original |
| **No text found** | Looks like a scan or picture | Press **Run OCR (up to 2 pages)** |
| **OCR text (uncertain)** | Text was guessed from the picture | Check every name, number and date. A whole line can be missing |
| **Extraction unavailable** | The PDF reader is not running | The original is kept. See below |
| **Encrypted PDF** | Locked with a password | The original is kept but cannot be read |
| **Unreadable PDF** | Damaged or not a valid PDF | The original is kept |
| **Too large to read** | Over the limit | The original is kept |

**When the PDF reader is offline:** ask the person who manages Butler to start it.
The message on screen may show a technical command meant for them. Then tick **I
started the PDF worker and want to try again** and press **Re-extract PDF text**.
Do not keep trying while it is off: every try adds a new version.

Every new reading creates a new version that is **Unreviewed** again.

## Look at the original

For a PDF:

1. Tick the box at the bottom: **Downloaded originals and JSON are unmanaged
   copies…**
2. Press **View original pages**.

Butler tries to draw up to 3 pages as pictures. Press **Hide original pages** to
close them. If a page is empty or looks incomplete, do not take that as the
content of the file: download the original and check it.
The protection around PDF reading is **not verified**; do not treat it as safe.

If you see **The original could not be shown here**, the file is still kept. You can
download it instead.

To save a copy, tick the same box and press **Download current original**. A copy
you downloaded is yours to protect. Butler cannot take it back.

## Review a document

Review means: "I compared the text with the original."

1. Open the document.
2. Press **Correct and review**.
3. Check the title and source.
4. Tick **I reviewed this text against its source; this is not independent
   verification.**
5. Press **Save document**.

You cannot tick the box for a PDF with no readable text.

Only reviewed documents are used to answer questions.

## Change, history and forgetting

Only the person who created the document sees these buttons.

- **Replace original**: upload a new file. You must review again.
- **Document history**: see earlier versions.
- **Forget document**, then **Confirm forget document**: removes the original and
  all versions. **This cannot be undone.** Downloads and older backups may still
  hold a copy. For an imported email, Butler keeps a fingerprint so the same file
  cannot be imported again.

**Check archive** and **Archive originals** copy originals to a second private
place on the computer, if one was set up. This is not a backup. If it says **Local
archive is not configured**, nothing was copied.

## Review an invoice

First review the document (above). Then, lower on the same page:

1. Press **Load invoice review**.
2. Press **Prepare invoice candidates**. Butler suggests values it found.
3. For each of **Issuer**, **Invoice number**, **Issue date**, **Due date**,
   **Total** and **Currency**, choose **Unknown** or **Confirmed by me**. You can
   press **Use … candidate at line …** to take a suggestion.
4. A confirmed value needs a line number in the document, or a note saying how you
   checked the original.
5. Write dates as `YYYY-MM-DD` and totals like `123.45`. Currencies: EUR, USD,
   GBP, CHF, CAD.
6. Tick **I compared these fields with the original and accept the
   confirmed/unknown decisions.**
7. Press **Save invoice field review**.

If you cannot confirm a value in the original, leave it **Unknown**.

Nothing is paid and nothing is sent.

**Find possible invoice duplicates** shows documents that look similar. These are
hints only. You decide.

## Approve a filing plan

A filing plan is only a proposed folder and file name.

1. Press **Suggest filing plan**. This needs a confirmed issuer, invoice number
   and issue date. Otherwise type a **Logical invoice folder** and **Proposed
   invoice filename**, then press **Save manual filing plan**.
2. Check the plan.
3. Tick both boxes and press **Approve filing plan only**.

Nothing has been filed yet. **Withdraw filing plan** takes it back.

## Request a filing (test destination only)

> This is a pretend destination. Butler records the file's fingerprint, place and
> size. **Your invoice is not copied and no real folder is written.** Do not rely
> on this to keep or archive an invoice.

1. Under **Synthetic filing execution**, read what will be filed.
2. Tick both boxes.
3. Press **Request synthetic filing**.

This needs a helper service to be running. Use **Refresh filing status** to look
again.

| You see | Meaning |
|---|---|
| **Pending** | Waiting. Nothing is final |
| **Unknown** (in the Attention inbox: **Outcome not confirmed**) | Butler cannot tell yet. It will check before it ever writes again. This can take about 15 minutes or more |
| **Filed in the synthetic metadata destination** | Recorded once in the test list |
| **Failed** | Not filed. Read the reason shown. A new try needs a new approved plan |
| **Cancelled** | Stopped; nothing filed. Read the reason shown |

You can press **Cancel unstarted filing** only before the first try.
