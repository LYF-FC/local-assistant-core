# Spec 111: undo a daily-briefing choice

ORG-02 / MVP-02 follow-up to spec 099 (confirm, dismiss, snooze) and spec 100 (busy-calendar rule). Synthetic data only. No provider, network, model or connector call. This document claims no gate acceptance and no status change.

## Source of this contract

This contract follows the slice brief: `scope.md` from the slice planner, released by standing delegation on verified `main` at `0ec5eef` (spec 110, PR #153), with the A5 test plan as reconciled by A1. The brief is not an owner-approved scope document. What the owner has said is limited to the decision recorded in DECISIONS.md ("Undo of daily-briefing choices", 16 December 2026): the undo migration and the `needs.undone` audit event are approved in principle; owner gate acceptance and real connector authority stay separate. The exact SQL, the neutral-pair constraint, the downgrade rule and the migration text are implementation choices made here, not part of what the owner approved, and they await owner review. Every question the owner has not answered is listed under "Open questions".

## What changes compared with specs 099 and 100

Spec 099 listed "no undo screen" as a limit and spec 100 withheld permanent dismissal of the busy-calendar rule "until an undo exists". Both documents stay as merged and are not edited. This slice adds the undo. It does **not** lift the calendar withholding: `POST /api/v1/needs/dismiss` for `calendar_overload_day` still answers 422 `needs.dismiss_withheld`, the control stays absent, and a dismissal already stored for that rule still hides nothing and has nothing to undo.

## Behaviour

A viewer can list and explicitly undo their own active choices. Undo returns one candidate to the neutral state: unconfirmed, and shown whenever its rule fires, as if the viewer had never chosen.

| Stored choice for (viewer, scope, rule, source) | Undo |
|---|---|
| `snoozed_until` later than now (active snooze) | becomes neutral; one `needs.undone` success event |
| `state = dismissed`, rule other than `calendar_overload_day` | becomes neutral; one `needs.undone` success event |
| neutral already (an earlier undo) | repeat: 200, `changed: false`, no write, no event |
| `confirmed` | 409 `needs.nothing_to_undo` (confirmations keep their current behaviour) |
| elapsed snooze (`snoozed_until` not after now) | 409 `needs.nothing_to_undo` (it already shows again) |
| `dismissed` for `calendar_overload_day` | 409 `needs.nothing_to_undo` (it hides nothing) |
| no row | 409 `needs.nothing_to_undo` |

A later confirm, dismiss or snooze replaces a neutral row exactly as it replaces any other row (latest action wins). A neutral row hides nothing and is not confirmed, so the briefing code needs no change.

### Interface

- `POST /api/v1/needs/choices`, body `scope`. Returns `{schema_version: 1, scope, items, truncated}`. Each item is `{code, rule, source_type, source_id, choice: "dismissed" | "snoozed", snoozed_until}`: identifiers and the choice only, no title or text. Items are the caller's own active hiding choices (snooze later than now; dismissal of a rule that supports it) whose record the viewer can still see under the eligibility the briefing and the actions share. At most 100 are returned, most recently chosen first; `truncated` is true when more exist. The read writes nothing and records no success event; denials follow the existing handling (`needs.*_denied`, audited).
- `POST /api/v1/needs/undo`, body `scope`, `rule`, `source_id`. Returns `{schema_version: 1, scope, code, state: "neutral", snoozed_until: null, changed}`.
- Both check what the other needs routes check: session, CSRF, origin and a current grant on the scope, in the same transaction. Only the caller's own rows are read or changed (`owner_id` is the authenticated viewer; no request can name another viewer). A second viewer, or a viewer whose grant was revoked, therefore cannot see or undo another viewer's choice. Undo does not need the source record to be visible still: it changes only the viewer's own row and reveals nothing.
- The row is locked (`SELECT ... FOR UPDATE`) before the decision, so competing requests from one viewer serialize: one performs the transition and writes the event, the others find a neutral row and answer `changed: false`.
- Audit: success writes `needs.undone` in the same transaction as the change, before release. Metadata is the candidate code and the choice it replaced (`from`: `dismissed` or `snoozed`). If the event cannot be written, nothing changes and no success is returned (503, as for the other needs actions). `needs.nothing_to_undo` is audited as a denial; it is a **newly recorded event type** that the 16 December decision does not name (see open question 5). Neither falls inside the technical audit summary, which counts only `auth.`, `admin.` and `operations.` events.

### Both briefing views

The needs panel gains a "Hidden by you" list below the candidates, loaded from `/choices`, with an Undo button on each entry; after an undo the briefing and the list reload. The parser refuses unknown rules, source types and choices, a missing snooze time, a snooze time on a dismissal, duplicate codes, more than 100 items and extra fields. The calendar permanent Dismiss control stays absent; the calendar rule can appear in the list as a snoozed item only.

## Database change (awaits owner approval of the migration text and downgrade rule)

Migration `0052_needs_choice_undo`, after `0051_asset_version_catalogue`, replaces one constraint on `needs_candidate_states`: `ck_needs_candidate_choice` additionally permits the neutral pair (`state IS NULL AND snoozed_until IS NULL`), and nothing else. No table, column, role or grant changes. The runtime role keeps SELECT, INSERT and UPDATE and still has no DELETE and no TRUNCATE; no row is deleted. Undo is an `UPDATE` of the existing row.

The owner approved "the undo migration" on 16 December 2026 without this text in front of them. The migration, the neutral-pair constraint and the downgrade rule below are drafted here for the owner's review and await owner approval.

**Downgrade.** The older constraint cannot hold a neutral row. The downgrade **refuses**, with an explanatory error and no change, while any neutral row exists, instead of deleting or rewriting viewers' choices silently. Reaching the earlier revision then needs a deliberate administrator action outside this slice (record a choice on those rows again, or remove them with separately authorized database access). When no neutral row exists, the downgrade restores the exact earlier constraint, loses nothing, and a later upgrade works. `needs.undone` audit events are never touched (audit rows are append-only), so audit history survives a downgrade and a re-upgrade.

## Clarifications

| # | Question | Taken |
|---|---|---|
| 1 | Migration number | `0052`, after `0051_asset_version_catalogue` (the single head on `main` at `0ec5eef`). |
| 2 | How a viewer finds a hidden choice | A viewer-scoped list (`/choices`) and a panel; the briefing itself never lists hidden items. |
| 3 | Repeat undo | Idempotent 200 with `changed: false`: a single durable reversal and a single success event. |
| 4 | Confirmations, elapsed snoozes | Not undoable (409); behaviour unchanged. |
| 5 | New privilege, role, DELETE, expiry, retention or session change | None. |
| 6 | Audit | One new success event type, `needs.undone` (named in the owner decision). The draft also records a denial event `needs.nothing_to_undo`, which the owner decision does not name; the owner has not answered whether it may be a new type (open question 5). |

## Open questions (the owner has not answered these)

1. Owner review and approval of the migration text, the neutral-pair constraint and the refuse-on-lossy-downgrade rule (the owner approved the migration in principle; these details were not part of it).
2. Whether an undone confirmation should be supported (the slice brief limits undo to snoozes and dismissals).
3. Whether `needs.nothing_to_undo` denials and the `/choices` read should be counted in any audit summary; this slice leaves them out.
4. The list cap of 100, and the split between a 409 and an idempotent 200 for "nothing to undo", are engineering choices awaiting the owner.
5. Authority for `needs.nothing_to_undo`. At the base `0ec5eef` the needs actions already record denials as `denied` audit rows under existing event names: `needs.dismiss_withheld` (422), `needs.invalid_snooze` (422), `needs.not_found` (404, for a candidate the viewer cannot choose) and `needs.session_denied` (401), plus the shared authority events `needs.session_denied`, `needs.csrf_denied` and `needs.scope_denied`. `needs.nothing_to_undo` does not exist there, so this draft adds an event type beyond what the owner named, and that is an authority mismatch. This slice does not decide it. Recommendation for the owner: reuse the existing taxonomy by recording the 409 refusal as `needs.not_found` (`identity.denied` takes the status and the event name separately, so the 409 status, the response body and the idempotent 200 stay exactly as specified), which adds no event type and weakens no audit. Until the owner answers, the code keeps recording `needs.nothing_to_undo`; one test assertion (`test_needs_candidate_controls.py`) names it, so a change is one line in `app/needs.py` plus that assertion, and the denial would still be recorded as a `denied` audit row.
6. Owner gate acceptance, a real browser run on the host and any real connector authority are separate and not claimed.

## Limits

- Undo returns a candidate to unconfirmed; an earlier confirmation is not restored.
- State rows hold identifiers only and stay after a record is forgotten; they are not part of any history export. A row for a record the viewer can no longer see is not listed.
- The list holds the 100 most recently chosen hiding rows before the eligibility filter, so stale rows could crowd out eligible ones only when more than 100 exist.

## Out of scope

Permanent dismissal of the calendar rule, undo of confirmations, bulk undo, time-limited dismissals, audit retention changes, session invalidation, temporary administrator privileges, any history export of choices, any provider or connector.
