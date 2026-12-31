# Spec 150: childcare connected to the rest of Butler

**Status:** design, 31 December 2026. Nothing is built. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

Three separate parts. Each can be built or left out alone.

## Part A: appointments in the agenda (first)

**Approval needed to build:** none for Butler's own agenda.

- **R1** An appointment or a planned vaccine in the journal offers "Add to the agenda". One tap creates it in Butler's agenda, with a link back.
- **R2** The agenda is seen by more people than the journal. It gets a neutral title such as "Appointment", which the parent can change before adding. The vaccine, the doctor and the reason stay in the journal.
- **R3** If the journal entry changes, Butler offers the change to the agenda. It never changes it alone.
- **R4** Writing to iCloud is not part of this. It follows Butler's calendar connection when that exists.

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

For A: a household member without the journal sees no health word, in the agenda, search or history. For B: a set of invented and badly lit pages, where no unreadable number is ever proposed. For C: after its own spec.
