# iPhone calendar and Reminders

Butler can hand an appointment to the iPhone's calendar and a task to its Reminders app, with one tap. [Specification](../specs/150-childcare-links/spec.md).

**Not yet tried on a real phone.** Names of actions can differ a little between iOS versions.

## Make the Shortcut once on each phone

1. In **Shortcuts**, tap **+** and name it exactly **Butler to iPhone**.
2. Add **Get Dictionary from Input**, with *Shortcut Input*.
3. Add **Get Dictionary Value** three times, for `kind`, `title` and `start`, and once more for `end`.
4. Add **If**, *kind* **is** `reminder`:
   - **Add New Reminder**: *title*, to your list, with an **alert** at *start*.
5. In **Otherwise**, add a second **If**, *kind* **is** `day`:
   - **Add New Event**: *title*, from *start* to *end*, **All Day** on, in your family calendar.
6. In that **Otherwise**:
   - **Add New Event**: *title*, from *start* to *end*, in your family calendar.
7. Run it once from Butler and allow access when the iPhone asks.

If a date field does not take *start* or *end* directly, put **Get Dates from Input** in between.

## Use it

- **Appointment or planned vaccine:** open it in the childcare journal, then **Add to the iPhone calendar**. The title is "Appointment" until you change it.
- **Task with a date:** open it in **Tasks**, then **Add to iPhone Reminders**.

## Good to know

- The copy and Butler are not linked. If something changes, change it in both.
- Tapping twice adds it twice.
- Whoever shares the calendar or the list sees the title. The journal's details are never sent.
- Without the Shortcut, an appointment can be downloaded as a calendar file.
