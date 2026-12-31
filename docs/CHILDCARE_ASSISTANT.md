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

The owner's yes of 31 December 2026 covers the purpose of each update and building it on a branch with invented data. It is not a yes to a merge, to a new right or to switching anything on. Each of those is asked separately, on the exact change.

| Order | Update | Spec | Before building | Before the merge, each its own yes | Before it is switched on |
|---|---|---|---|---|---|
| 1 | A local model reads what is written | [143](https://github.com/LYF-FC/local-assistant-core/pull/204) | Decided | The merge. The relay's way to the home computer and its volume | Yes to activation, after a model is clearly better than the rules |
| 2 | Ask the journal a question | [144](../specs/144-childcare-questions/spec.md) | Decided. Built on a branch | The merge | Comes with the journal |
| 3 | Handover and the doctor's page | [149](../specs/149-childcare-handover-and-doctor/spec.md) | Decided. Built on a branch | The merge | Comes with the journal |
| 4 | Save everyday entries at once, with Undo | [145](../specs/145-childcare-quick-save/spec.md) | Decided. Built on a branch | The merge | Each parent, on their own phone |
| 5 | Correct by saying it | [146](../specs/146-childcare-spoken-corrections/spec.md) | Decided. Built on a branch, with word rules | The merge | Comes with the journal |
| 6 | One press to speak (step A) | [148](../specs/148-childcare-capture-anywhere/spec.md) | Decided. Built on a branch | A try on a real phone. The merge | Each parent makes the Shortcut |
| 7 | Appointments in the iPhone calendar, tasks in Reminders (part A) | [150](../specs/150-childcare-links/spec.md) | Decided. Built on a branch | A try on a real phone. The merge | Each parent makes the Shortcut |
| 8 | Reminders on both phones | [147](../specs/147-childcare-phone-notifications/spec.md) | Decided. The Home Screen icon must first pass its check on a real phone | The merge. The new table. The new right. The sender's way out to Apple | Yes to activation, then each parent on their own phone |
| 9 | Speak and put the phone away (step B) | [148](../specs/148-childcare-capture-anywhere/spec.md) | Decided | The merge. The new table. The new right. The route that accepts a phone's key | Yes to activation, then each parent makes a key |
| 10 | A photo becomes entries (part B) | [150](../specs/150-childcare-links/spec.md) | Decided | The merge. Any new table or right | Yes to text recognition on the family installation |
| 11 | Things that run out (part C) | [150](../specs/150-childcare-links/spec.md) | **Not decided.** Its own spec for the shopping list, then a yes to that design | The merge. The new table. The new right | Yes to activation |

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
