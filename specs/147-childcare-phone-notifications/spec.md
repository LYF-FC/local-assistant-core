# Spec 147: reminders that reach both phones

**Status:** design, 31 December 2026. Nothing is built. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

**Owner approval needed before building:** a migration, a grant and new outbound access to Apple's push service.

## What the parents see

- **R1** From the Home Screen icon, each parent can turn on notifications for that phone and turn them off again.
- **R2** A medicine or vitamin reminder that is due, and a vaccine two weeks ahead, notify both parents. When one parent clears it, no second notification follows.
- **R3** The text on the locked screen is general: "Butler: a reminder is due". The name of the child or a medicine is never in it. The detail is in Butler, after signing in.
- **R4** Quiet hours and the daily limit are those each parent already set. A reminder with a set time is not moved by the daily limit, only by quiet hours, and Butler shows that it was held back.
- **R5** Butler shows whether the last notification was accepted by Apple. That is not proof that anyone saw it, and the page says so.

## How it works

- **R6** Web Push for Home Screen web apps (iOS 16.4 or later). No App Store app and no Apple developer account.
- **R7** A separate sender is the only process with a way out, and only to Apple's push addresses. The API and the database stay as they are.
- **R8** The message is encrypted for the phone. Apple can see that a message was sent, when and to which phone, not its text.
- **R9** One table holds each phone's push address and keys. They are secrets: never shown, never logged, never in an export.
- **R10** Revoking a phone's sign-in removes its address. An address that Apple refuses is switched off, not tried again.
- **R11** The existing delivery record is extended with this channel, so a crash never sends twice.

## Before building

The Home Screen icon must first keep its sign-in on a real phone (`docs/HOME_SCREEN.md`). If it does not, this spec waits.

## Proof

A synthetic push service in CI; no private word in any message; a revoked parent gets nothing; restart in the middle of a send; an older backup does not send old reminders; then one real test on each phone with a test account.
