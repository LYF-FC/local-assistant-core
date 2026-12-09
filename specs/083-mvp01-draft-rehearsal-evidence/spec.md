# Spec 083 — Executable rehearsal evidence for local invoice drafting

Adds three modes to `scripts/mvp01-owner-check.py` that exercise the [spec 082](../082-mvp01-local-invoice-drafting/spec.md) journey over the rehearsal's real HTTPS API, following specs 076–078. Standard library only, exported public CA, synthetic data. Spec 082 behaviour, dependencies and infrastructure are unchanged.

## What is checked

| Mode | Evidence |
| --- | --- |
| `draft-journey` | Synthetic invoice mail imported once and replayed; source reviewed; candidates prepared as an undecided review owned by the signed-in user; a stale draft request refused; the draft response bound to document, revision, SHA-256, scope and review revision with no execution authority; every suggestion equal to Butler's own saved candidate and source line; asking for a draft changes nothing; manual decision; no further draft once decided; plan approval alone starts nothing; filing refused without consent; one filing, one attempt; repeated import and consent add no record. |
| `draft-verify` | After a restart: same document, decision, plan and single Filed request; replays again add nothing; with the two `status` ledger counts, exactly one new effect. |
| `draft-peer` | The second synthetic user is refused the owner's draft, review, document, filing history and filing request in three scopes. |

The invoice is `scripts/mvp01-owner-fixtures/invoice-draft.eml` (MVP01-2026-083), kept in `member_a_private` so the spec 076/077 household answers are unaffected. The manual decisions are fixed fixture values; they are never copied from a draft.

## Draft states

The checker follows the returned state and never judges model text or which fields the model selected.

| State | Reported as | Exit |
| --- | --- | --- |
| `drafted` | `PASS D4 local draft produced` | 0 |
| `disabled`, `unavailable` | `BLOCKED D4` | 3 |
| `abstained`, `invalid` | `NO-DRAFT D4` | 3 |
| `no_candidates`, an unknown state, a refused or withheld request | `FAIL` | 1 |

Exit 3 means the manual journey passed and the state file was written, but **drafting was not evidenced**.

## What is not checked

- No real invoices, real accounts, connector, real folder or NAS, and no production installation. Filing is the synthetic metadata ledger.
- No model accuracy or usefulness, and no browser interface.
- `scripts/mvp01-owner.sh` does not compose `invoice-drafts.override.yml`, so its stack reports `disabled`. A `drafted` result needs a disposable stack with that override, the `invoice-drafts` profile, an enabled and digest-pinned profile and the host model. This slice adds no provisioning and has not verified that composition.
- Revocation or change during inference, and a second user within the same scope, remain covered by the spec 082 tests only.
- A script run is agent evidence, not owner acceptance.
