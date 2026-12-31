# Spec 150: childcare connected to the rest of Butler

**Status:** design, 31 December 2026. Nothing is built. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

Three separate parts. Each can be built or left out alone.

## Part A: appointments in the iPhone calendar, tasks in Reminders (first)

**Status:** built on a branch, 31 December 2026. Synthetic evidence only; the Shortcut was not tried on a phone. **Approval needed to build:** none. No migration, grant, role, route or outbound access.

**Decided by the owner on 31 December 2026:** appointments go to the family's iCloud calendar. A task with a date stays in Butler and also goes to the Reminders app of the phone. The first design wrote into Butler's own agenda; that agenda only holds copies of other calendars and has no events of its own.

- **R1** An appointment or a planned vaccine with a date offers "Add to the iPhone calendar". An open task with a date offers "Add to iPhone Reminders".
- **R2** The calendar is seen by more people than the journal. It gets a neutral title, "Appointment", which the parent can change before adding. The vaccine, the doctor, the reason and the note are never handed over. A task keeps its own title.
- **R3** One tap runs a Shortcut on the phone, "Butler to iPhone", which the parent makes once. It gets a kind, a title and times, inside the phone. No server is involved, and Butler does not learn whether it worked. A calendar file can be downloaded instead.
- **R4** The copies are not linked. Butler cannot see, change or remove them, and says so.
- **R5** Nothing is added by itself. Adding every new task without a tap would need a way for the phone to read Butler's tasks; that is a separate decision.

**Why a Shortcut:** a web page cannot write to the calendar or Reminders of an iPhone, and Apple's current Reminders cannot be reached from a server through the open calendar protocol.

## Part B: a photo becomes entries (second)

**Owner approval:** reading photos of prescriptions was approved in purpose on 31 December 2026. The text recognition is an isolated candidate today; running it on the family installation still needs its own yes, and so does any new table or right.

- **R5** A photo of a prescription or a vaccine page is read on the Mac mini. Butler proposes a medicine plan (spec 140) or vaccines (spec 138), with the part of the photo beside each value.
- **R6** Every value waits for the parent. An amount, an interval or a lot number that is not clearly readable is left empty, never completed.
- **R7** The photo is removed after the review unless the parent chooses to keep it in the private documents.

## Part C: things that run out (third)

**Not approved yet:** the shopping list needs its own design first, then a yes to its migration and grant. Butler has no shopping list today (HOME-06 is planned).

- **R8** "Last pack of diapers" or "almost out of vitamin D" proposes a line on a household shopping list.
- **R9** The list shows the thing to buy and who asked, nothing about the child. Household members who cannot see the journal can see the list.
- **R10** Ticking it off removes it from the open list. Butler buys nothing and suggests no shop.

The list belongs to the household, so its own spec comes first and this part only adds to it.

## Proof

For A: no health word in what is handed over; a title cannot change which Shortcut runs or add a line to the file; then one real try on each phone. For B: a set of invented and badly lit pages, where no unreadable number is ever proposed. For C: after its own spec.
