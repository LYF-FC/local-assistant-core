# From a journal to an assistant: the next childcare updates

Asked by the owner on 31 December 2026: look at the whole use of childcare in Butler and improve it, because Butler is meant to be a local AI that simplifies daily tasks.

**Today:** the parents write, Butler structures and keeps. It is careful and gives little back.
**Goal:** less to do for each entry, and something useful in return, without advice about the child's health.

## A day with these updates

1. 7:00. "Slept until 6:50, bottle 180." Both are saved, with Undo.
2. 9:30. Action button: "wet diaper". Done with one hand.
3. 14:00. The other parent takes over and reads one screen: last meal, nap, the medicine at 13:10.
4. 14:05. "No, it was 150." Butler shows the bottle before and after.
5. 20:00. Both phones: a reminder is due. One parent clears it, for both.
6. Before the doctor: one page with 14 days.

## The updates, in build order

| Order | Update | Spec | Needs from the owner first |
|---|---|---|---|
| 1 | A local model reads what is written | [143](https://github.com/LYF-FC/local-assistant-core/pull/204) | Yes to the relay's host access and the merge |
| 2 | Ask the journal a question | [144](../specs/144-childcare-questions/spec.md) | Built on a branch. Yes to the merge |
| 3 | Handover and the doctor's page | [149](../specs/149-childcare-handover-and-doctor/spec.md) | Built on a branch. Yes to the merge |
| 4 | Save everyday entries at once, with Undo | [145](../specs/145-childcare-quick-save/spec.md) | Built on a branch. Yes to the merge |
| 5 | Correct by saying it | [146](../specs/146-childcare-spoken-corrections/spec.md) | Nothing more |
| 6 | One press to speak (step A) | [148](../specs/148-childcare-capture-anywhere/spec.md) | Built on a branch. A try on a real phone, then yes to the merge |
| 7 | Appointments in the agenda (part A) | [150](../specs/150-childcare-links/spec.md) | Nothing |
| 8 | Reminders on both phones | [147](../specs/147-childcare-phone-notifications/spec.md) | Decided: yes. Then the check on a real phone |
| 9 | Speak and put the phone away (step B) | [148](../specs/148-childcare-capture-anywhere/spec.md) | Decided: yes |
| 10 | A photo becomes entries (part B) | [150](../specs/150-childcare-links/spec.md) | Decided: yes |
| 11 | Things that run out (part C) | [150](../specs/150-childcare-links/spec.md) | Its own spec for the shopping list |

Updates 2 and 3 share their calculations. Updates 4 and 5 share Undo.

**None of this delays the launch of the journal.** The launch still waits for the Synology sign-in check, the recovery tooling and the owner's yes. After two weeks of real use, the order from 6 on is looked at again.

## Decisions of the owner

1. **Quick save.** May clear feeding, diaper, sleep and hygiene entries be saved without a tap, with Undo? **Decided on 31 December 2026: yes.** Medicines and anything doubtful always wait.
2. **Notifications.** May Butler send "a reminder is due" through Apple's push service? Apple sees when and to which phone, not the text. **Decided on 31 December 2026: yes**, after the Home Screen icon passed its check on a real phone. The new table and right are still shown to the owner before the merge.
3. **A key on each phone** that can only add a text to a list to check. **Decided on 31 December 2026: yes.** The new table and right are still shown to the owner before the merge.
4. **Photos.** May the text recognition run on the family installation, with the photo removed after the review? **Decided on 31 December 2026: yes**, Butler may read photos of prescriptions. Running the text recognition on the family installation is still shown to the owner before the merge.

## Lines that stay

- No medical advice, no dose or interval proposed by Butler, no "yes, you can".
- The model never decides a number, never sees more than it needs and never leaves the home computer.
- No score, no comparison with other children, no streaks.
- Only the parents see the journal. Whatever leaves it (agenda, list, notification) carries no health word.
- No update adds a form or a button for something that can be said.
