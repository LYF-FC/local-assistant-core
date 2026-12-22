# Spec 121 — Parent-only childcare journal foundation (v0.0.3γ)

Draft based on the owner's γ briefing. Base: `c677e5c488c26c80e04f1d4c11ab7923288632da`. Related register entries: CARE-01 through CARE-05. Use synthetic data for engineering. Preserve the existing `parents_child` boundary.

## First implementation slice

The owner approved synthetic implementation and validation of the dedicated journal schema and parent-only access rules on 22 December 2026. Implement the typed phone journey first. One screen contains the daily timeline, latest entry, one text input and inline review for proposed events. Confirm or resolve possible duplicates before saving, preserve optional values and explicit times, and make both confirmed parent contributions visible to the permitted parents. Use the existing identity and audit mechanisms and the minimum grants in [storage.md](storage.md).

This authorization covers the first migration and narrowly scoped grants for this design. Use isolated synthetic data and exercise the real restricted PostgreSQL role and mobile browser. Voice, the historical note, shared reminders and family deployment have their own implementation and activation checks.

## Parent journey

Both parents use the same mobile web journal over the VPN. A parent writes or speaks in the selected language (French, Spanish or English). Butler proposes one or more structured events, asks short event-specific follow-ups where useful, and shows a quick review before the parent saves. Detail fields are optional. A missing value stays unknown. The occurrence time defaults to entry time and an explicit time or correction overrides it. Record both occurrence and entry times with provenance.

The landing view shows today's timeline and the last logged event. Include feeding and milk, foods and ingredients, diaper changes, sleep, hygiene and skin care, vitamins and medicine, observations, temperature and symptoms, mood, growth, milestones, vaccines and appointments. A compact visual summary can provide a second view over the same timeline; it uses the same underlying records.

When the second parent saves a likely duplicate, ask whether it is the same event. If confirmed, complete the existing event using the supplied details and preserve both contributions. If it is different, retain both events. Show conflicting values for review before merging. Corrections preserve history.

## One-screen phone experience

Daily use happens on one phone screen over VPN. Keep today's timeline, the latest event, shared reminders, one text input and one voice control together. Parents can describe several events in one entry. Butler fills the structured details in the draft and shows a compact inline review with one Save action for confirmed entries. Optional detail fields stay out of the default flow and are editable inline when needed. A concise report with no ambiguity can be saved without filling a form or choosing event categories.

Ask a short inline question when the answer would clarify an event, resolve a likely duplicate, or let the parent safely confirm a medicine instruction. Optional follow-ups are easy to skip and the missing details remain unknown. If one item in a batch needs a decision, the parent can save the clear items and leave the unresolved item in review. Show correction, duplicate choices and reminder actions inline. Open history, archive review and product instruction management on demand without replacing the daily capture flow.

## Private historical import

Support the entire supplied note. Keep the original in the parent-only archive and place clearly child-related entries on the historical timeline. Queue ambiguous entries for parent review, including uncertain subject, date, time or meaning. Parent-only entries stay in the original. Confirmed historical food entries count toward food history. Never use historical medicine entries to create or activate a new reminder without a parent-confirmed instruction and a current applicable event.

## Shared reminders and health records

Reminders are in-app and visible to both parents. Clearing a reminder clears it for both and is distinct from recording an administration. A confirmed vitamin administration clears that day's reminder for both. When a medicine lacks a verified product instruction, record the reported administration and ask the parent to create the instruction. Both parents can manage and verify instructions. A saved verified default amount is shown in review with its provenance. Missing values stay unknown. Present a next eligible time only from the applicable verified instruction and confirmed last administration. This is a timing display, with no autonomous prescribing, dose changes, or administration. Keep instruction edits, administration events and reminder actions auditable and distinct.

## Food follow-ups

A new food at lunch is due again at the second lunch after the first offer. Recognize lunch from a proper meal with protein after breakfast and ask when unclear. Mixed dishes count by ingredient. Offering counts as tasting in both follow-ups and food history, preserving an explicit quantity or observation when supplied. A possible reaction pauses follow-ups until either parent explicitly resumes them. Show up to five previously eaten foods ordered by oldest recorded serving. An exclusion lasts until a parent brings that food back.
