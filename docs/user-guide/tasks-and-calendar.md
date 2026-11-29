# Tasks, reminders, routines and calendar

## Tasks

Open **Tasks and agenda**.

### Add a task

1. Press **Add task**.
2. Fill in **Task title**. Add **Task details** if you like.
3. **Assigned to**: **Me**, or **Unknown / unassigned**.
4. **Due at (your local time)**: leave it empty if you do not know.
5. Press **Save task**.

### Work with a task

Click the task title. If you created it, you can use **Edit task**, **Mark done**,
**Cancel task**, **Reopen task**, **Task history** and **Forget task…**.

Use **Task status** and **Agenda view** to filter, for example overdue tasks or
tasks with an unknown due date.

You cannot assign a task to another person yet.

## Reminders

A due date does **not** remind you. You set a reminder separately.

1. Open your task in **Tasks and agenda**.
2. Scroll to **Remind me in Butler**.
3. Press **Schedule reminder**.
4. Choose **Remind me at (your local time)**.
5. Press **Save reminder**.

Important:

- Reminders appear **only inside Butler**. No phone, email or computer alert.
- You must open **My reminders** and refresh to see them.
- A helper service must be running. The person who manages Butler starts it. A
  basic setup does not start it.
- Only you see your reminder, even on a shared task.

When it arrives, press **Acknowledge reminder**. This does not finish the task.
Use **Reschedule or snooze** or **Cancel reminder** if needed. Finishing,
cancelling or forgetting a task cancels its reminder.

### Quiet hours

In **My reminders**, press **My reminder preferences**. Unless you change them:

- reminders are on;
- the time zone is `Europe/Paris`;
- quiet hours are 22:00 to 08:00;
- at most 5 reminders a day.

Quiet hours and the daily limit **delay** a reminder. They do not delete it. Check
that the time zone is yours.

## Routines (repeating tasks)

1. Open **Recurring routines** and press **New routine**.
2. Fill in title, time zone, time, **Repeat pattern** (daily or weekly), **Repeat
   interval**, **First date** and **Last date** (at most 366 dates).
3. The time zone starts as `UTC`. Change it to yours, for example `Europe/Paris`.
4. Tick the reminder box if you want a reminder for each task.
5. Press **Preview routine plan** and check the dates. The preview lasts one minute.
6. Tick **I authorize future task creation…** and press **Save authorized
   routine**.

A helper service must be running to create the tasks. If Butler was off, it does
not create a pile of old tasks: only the latest one, and only if it is less than
24 hours late.

You can **Pause routine** or **Resume future routine**.

## Calendar

> Butler is **not** connected to your calendar. What you see was pasted in by hand
> or comes from a made-up test source. Adding data by hand needs a technical file
> format; ask the person who manages Butler. The format is described in
> [Calendar snapshots](../CALENDARS.md).

1. Open **Calendar and briefing** and choose the **Calendar scope**.
2. Set **Briefing day** and **Display timezone**.
3. Press **Refresh daily briefing**.

Read **Calendar coverage** first. It tells you how old the data is and whether it
covers that day. Old or missing data is **not** a free day.

To add data: type a **Calendar label**, press **Add calendar source**, paste into
**Complete calendar snapshot**, press **Preview calendar import**, then **Import
previewed window**.

Butler never changes a calendar and never creates tasks from calendar text.

## Daily overview

1. Open **Daily overview**.
2. Choose scope, day and time zone.
3. Press **Refresh overview**.

You see that day's events and due tasks, your reminders and documents that need
attention. It shows only the first page of each list, and clears after a minute.

## Attention inbox

1. Open **Attention inbox** and choose the **Inbox scope**.
2. Press **Refresh inbox**.

It lists pending approvals, filing and notification failures, documents to review,
delivered reminders and overdue tasks. It only shows and links. It cannot approve,
retry or finish anything.

If a section says **Unavailable**, it could not be read. That is not the same as
empty. Use its **Retry** button.

Approvals are shown for information only. There is no screen to decide them.
