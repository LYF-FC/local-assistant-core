# Spec 147: reminders that reach both phones

**Status:** design, 31 December 2026. Nothing is built. Part of [the childcare assistant](../../docs/CHILDCARE_ASSISTANT.md).

**Owner approval:** the purpose and building on a branch were approved on 31 December 2026. Still needed, each on the exact change before the merge: the migration, the grant and the new outbound access to Apple's push service. Then a yes to switching it on.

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
- **R11** The existing delivery record is extended with this channel. Before each send the sender records "sending" and commits; after it, what Apple answered.

### When it is not known whether a send arrived

A push service cannot promise exactly one. If the connection breaks or Butler stops after sending and before the answer is stored, the message may or may not have been accepted.

- **R12** Such a send is recorded as **not known**, never as sent or failed. At a restart, every "sending" without an answer becomes "not known".
- **R13** A "not known" send is tried once more, two minutes later, only if the reminder is still due and nobody cleared it. A missed medicine reminder is worse than a second line on the screen, so **a parent can see the same reminder twice, at most**. After the second try nothing more is sent, whatever its result.
- **R14** Both tries carry the same topic, so that Apple can replace a message it still holds, and the same tag, so that the phone can replace one already shown. Whether an iPhone does this is checked on a real phone; Butler does not rely on it.
- **R15** A clear refusal is not "not known". "Busy" or a server error is tried again up to three times, within one hour of the time due. "Gone" switches that phone's address off. Any other refusal ends it.
- **R16** Every message expires after one hour, so a phone that was off does not show an old reminder as new.
- **R17** The reminders page says "sent", "not sent" or "not known if it arrived" for each phone. The reminder itself stays open in Butler until a parent clears it, whatever happened to the message.
- **R18** After a restore of an older backup, every send that was waiting, sending or not known is closed without sending. The reminders show in Butler.

## Before building

The Home Screen icon must first keep its sign-in on a real phone (`docs/HOME_SCREEN.md`). If it does not, this spec waits.

## Proof

A synthetic push service in CI; no private word in any message; a revoked parent gets nothing; a stop at each point of a send (before it, after it and before the answer is stored, after) with at most two messages; a refusal of each kind; an older backup does not send old reminders; then one real test on each phone with a test account.
