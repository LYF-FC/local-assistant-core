# Decisions

> Decision log: design and scope decisions. Explicit owner-approved decisions recorded here rank above [PROJECT_MASTER.md](PROJECT_MASTER.md) until reflected in it, and must be reflected in it. Delivery status of what was decided is owned by the master, not recorded here. Historical decisions are not rewritten.

Local structured authority, explicit current permissions, transactional minimal audit, restricted roles and deterministic workflows are foundational. Production and external integrations remain gated. Small document BYTEA staging is temporary; durable archive remains separate. See [architecture](ARCHITECTURE.md), [security](SECURITY.md) and [CI](docs/CI_COMPUTE.md).

## Scope and delivery reconciliation

The complete generic [register](docs/FEATURE_REGISTER.md), [MVP acceptance](docs/MVP_ACCEPTANCE.md) and [explicit reconciliation](docs/SCOPE_RECONCILIATION.md) supersede abbreviated source-snapshot planning as an exhaustive scope description. Short views must retain parent mappings and may not remove long-term requirements. Overlaps remain explicit; private configuration and historical evidence stay outside Git.

Development proceeds in substantial dependency-aware batches after owner review/merge of the planning PR. Finish local verification before one completed batch push where practical; required CI failures and review fixes justify additional runs. There is no commit cap or fixed PR countdown. No auto-merge. Synthetic engineering, merged delivery, host/provider acceptance and release certification are distinct.

FastAPI/PostgreSQL/React, Windmill/Home Assistant and separate NOMAD boundaries remain. Local storage/test adapters can unblock development without real NAS/provider access. Calendar writes, alternate orchestrators/frameworks, external AI, production and private namespace conversion remain separately reviewed choices, not incidental authority from this scope.

## Local archive transition — spec 050

Keep original bytes in PostgreSQL while introducing explicitly provisioned local disk copies. A pre-copy committed immutable root binding makes cleanup obligations durable; status re-verifies bytes rather than persisting a stale success flag. This deliberately separates storage failure/recovery acceptance from PDF/OCR parser changes. It does not replace Synology as the intended durable archive layer or activate a live share. No configuration change can silently discharge a bound document's managed-copy cleanup obligation.

## PDF derivation — spec 051

Extend the existing document lifecycle rather than create a second ingestion store. Preserve exact originals on extraction failure, expose bounded failure states, and require explicit owner review before citation. A separate local worker confines native parsing; upload idempotency is owner-scoped and payload-bound. Re-extraction creates an unreviewed version with build provenance. OCR and structured field extraction remain separate dependencies; this supersedes no original storage or deletion contract.

## Explicit bounded OCR — spec 052

OCR is an explicit owner derivation, never an automatic fallback or accuracy assertion. Preserve the exact source and previous derivations; expose uncertainty and require fresh review before citations. Keep the existing text mode as default and use an additive validator migration. Structured fields/uncertainty and filing remain separate retained outcomes.

## Reusable household installations — approved 8 November 2026

Retain the original 135 requirements and add INSTALL-01–12, bringing the register to 147. Develop one shared core with independent private installations, configurable members, safe templates, optional feature lifecycle and tested upgrades. Stable software keys are distinct from local identities. Enabling a feature grants no content permission; disabling is not deletion. Finish this milestone before legacy private-data adoption or a reusable-installation release; independent document work can proceed. [Detailed contract](docs/CONFIGURABLE_INSTALLATIONS.md). No runtime/schema change, account provisioning, deployment or migration is authorized by this documentation update.

## Task/model specialization investigation — approved 8 November 2026

Add RND-04/05 to the prior 147 requirements (149 total), retaining all existing scope. Compare one general local model with task specialists, and dense with sparse MoE, using current primary sources and reproducible task/hardware measurements. No architecture is preferred in advance; keep negative findings and adopt/defer/reject rationale. Multi-model routing implementation, weight downloads/experiments and production promotion remain separate steps. [Contract](docs/LLM_RESEARCH.md).

## Scoped source answers — spec 053

Begin local document answering with exact source quotations rather than unvalidated generated assertions. Model-disabled source search remains useful offline. Keep the local selector behind a default-disabled explicit model/digest configuration, current grants, two-phase audit and strict citation validation. This chooses an adapter protocol, not model weights, dense/MoE architecture, task-routing strategy or production activation. Free-form synthesis/conversation and real FR/ES/EN quality remain retained requirements.

## Calendar and briefing — spec 054

Implement the normalized complete-window boundary and deterministic briefing before activating calendar accounts. Full snapshots are bounded and all-or-nothing; omissions only imply removal in overlapping coverage. Preserve recurrence identity and original zone, reject contradictory sequence/cursor/fetch data and retain last good content on offline/failure. Do not infer cross-calendar duplicates or choose between overlaps. Live provider semantics, writes/mirroring and installation onboarding remain separate.

## Recurring routines — spec 055

Begin recurrence with explicit finite plans, earlier-fold/skip-gap rules and latest-only bounded downtime catch-up. Correct/resume affects future creation; stable routine/local-date identities cannot replay a materialized date. Pause/correction cancels linked active reminders; aggregate forgetting scrubs generated task copies/history. Use existing in-app reminder policies and keep external send/activation separate. No monthly/exception/calendar or production claim follows.

## Invoice field review — spec 056

Extend source review with deterministic bounded candidates and explicitly attested confirmed/unknown fields before mailbox/filing work. Human review is not model confidence or payment authority. Duplicate hints preserve conflicting originals and never approve deletion/filing; DOC-04 cleanup remains distinct. Derived-only forgetting is terminal and retains the original; aggregate document forgetting scrubs derived copies in the same transaction. See [contract](docs/INVOICE_REVIEW.md).

## Reviewed invoice filing plans — spec 057

Deliver reviewed logical naming/destination proposals before an apply adapter. Reuse source-bound invoice history and forgetting; avoid duplicate original/approval stores. A plan approval cannot become a ticket for future autonomous execution. Unknown fields need explicit manual paths; destination inventory/authorization/collision/containment and exactly-once effects remain separate. [Limits](docs/INVOICE_FILING_PLANS.md).

## Offline email intake — spec 058

Preserve original email before live mailbox integration using a strict offline single-attachment boundary. Raw email can contain incidental private context, so shared document access does not grant envelope access. Exact raw-message replay is distinct from semantic forwarded-copy/business dedup. Terminal forgetting retains only a disclosed private message-checksum tombstone; scrub raw content, initial filename and attachment checksum. Do not treat sender headers or plan approval as authority. [Rationale/limits](docs/OFFLINE_EMAIL_INTAKE.md).

## Feature overview and scope review — spec 059

Publish individually reviewed requirements without deleting/merging canonical IDs or approving candidate additions. Distinguish engineering slices, accepted MVP user journeys and full retained feature contracts. A shared primitive can satisfy multiple requirements while permissions and acceptance remain separate. Existing milestone labels stay; v1.2 remains unallocated. This decision records review/measurement discipline, not acceptance of every recommendation or new runtime architecture. [Method and recommendations](docs/FEATURE_REVIEW.md).


### Spec060 (merged PR #15): explicit installation initialization and reviewed templates

[Contract](docs/INSTALLATION_SETUP.md): migration/read do not mint installation identity; first confirmed initialization does. Defaults are bounded setup state, not global rewrites of existing timezone/language records. Shareable allowlisted templates carry only languages/timezone; independent initialization creates fresh identity, private recovery preserves identity. Readiness is an informational dependency catalogue with no activation controls or health claims. Existing trusted provisioning remains required; onboarding, dynamic grants, lifecycle compaction and feature controls remain open.


### 9 November 2026 — approve the deferred review programme

Owner approved all individual/whole-product review recommendations, generalization/consolidation/validation/challenge work, the shared implementation map and former candidates A–F. [Contract](docs/DEFERRED_REVIEW_PROGRAMME.md). Schedule after the entire pre-review 149-reference implementation scope and later stages; this supersedes earlier pending-approval labels and proposed priority shifts, without delaying existing safety duties or earlier MVP acceptance. Preserve all baseline outcomes/IDs and original 99 counts; add REV-01–06 as planned supporting bundles with parent mapping, not six independent product features. Existing behavior can satisfy an improvement without needless rewriting. No production/provider/private-data authorization is conferred. Spec060 merged PR15 provides partial installation foundations, not complete installation acceptance.


### Spec062 (merged PR #17) — compose baseline attention without another queue

Use [an explicit daily overview](docs/DAILY_OVERVIEW.md) over existing scoped APIs, retaining separate owner/domain authority and honest first-page/freshness limits. Keep sign-in landing behavior and require manual refresh; do not add ambient all-scope queries, a global approval claim or a new mutation surface. Destination context is in memory and server-reread, never an authority token. Full review/refactoring directions remain deferred; existing MVP usability/privacy obligations continue now.


### Spec063 design — financial input is not a forecast or action authority

[The capture contract](docs/FINANCIAL_CAPTURE.md) separates owner-recorded confirmed inputs, assumptions, forecasts and unknowns; accepted plans require payload-bound record-only acknowledgement and reset on material correction. Store typed financial records with server validation, not arbitrary Memory profiles labelled as finance. Existing finance scope remains owner-private with explicit current grants. This is a future implementation boundary, not permission to calculate, connect providers, transfer funds or adopt private data.


### Spec064 (merged PR #19) — deliver the finance server boundary independently

Implement [typed storage/API](docs/FINANCIAL_REGISTER_API.md) and its PostgreSQL/recovery evidence before the financial UI. Unknown versus zero/forecast, current owner/grant and record-only plan acknowledgement are server-enforced. Corrections reset acceptance; generic approvals/Memory do not confer financial authority. This is a bounded foundation, not reduced FIN-06 scope. UI/freshness/whole-MVP and later finance remain required.


### Spec065 (merged PR #20) — finish the financial owner workflow

Use [explicit typed forms and separate acknowledgements](docs/FINANCIAL_UI.md) for plan-record acceptance, private-copy export and managed forgetting. Unknown amounts stay null; zero and forecasts keep explicit labels. Kind/owner/scope cannot change through correction, and accepted plans grant no execution authority. Reuse reviewed APIs; no backend/schema changes or new finance calculation. Dashboard promotes only verified merged PR19 server evidence, preserving the original 99 cohort and later/deferred scope.


### Spec066 (merged PR #21) — observations must retain uncertainty

Use [explicit observed/configured/disabled/unknown states](docs/OPERATIONS_OVERVIEW.md), not a global green health badge. Installed versions do not establish approval/support/license/advisory status. Preserve INSERT-only runtime audit access: audit review stays unavailable until a narrow separately reviewed projection exists; OPS-10 is retained. Sample only current actor technical-admin jobs, without payloads/global counts/overdue inference.


### Spec067 (merged PR #22) — bounded search before complete unified inbox

Prove delivery semantics against a [synthetic channel](docs/NOTIFICATIONS.md) before any real connector: commit the attempt claim before sending, treat timeouts as unknown and reconcile by lookup instead of resending, and keep one delivery per reminder cycle. Real providers need a separate spike and authorization.

Execute approved invoice plans only through a [separate, exact, single-use owner request](docs/FILING_EXECUTION.md) that is consumed atomically by the first claim and bound to one owner, scope and plan revision; plan approval stays non-executable. Define destination identity by an explicit canonical-path policy and treat its hash as a uniqueness handle, not a security boundary. Describe the guarantee as single claimant plus reconcile-before-retry, conditional on a destination that honours a key and answers lookup; never as unconditional exactly-once. Forgetting is a first-class operation that scrubs keys and history snapshots idempotently while keeping history append-only.

Use [one explicit scope and two existing libraries](docs/SCOPED_RECORD_SEARCH.md), with honest page/unavailable/review labels. Do not call first pages complete global search or generate rankings/advice. Keep pending approvals, Memory/finance/Work and semantic search requirements open. Current-source rereads and minimal navigation targets prevent old matches becoming edit authority.


### 10 November 2026 — synthetic MVP first, real connectors by spike, real data last

Complete the everyday MVP against synthetic data/adapters before real services. Validate high-risk adapters (calendar and notification first, then mail intake and local model) through short time-boxed spikes using throwaway accounts and synthetic content, ideally before further features depend on their sealed schemas. Use real private data only last, under separate authorization. Rationale: keeps private data out of development and keeps activation gated while reducing late surprises from provider behaviour. A spike confers no production authority and each account/data flow needs explicit approval. See the [roadmap strategy](ROADMAP.md#delivery-strategy--synthetic-mvp-first-then-connector-spikes-agreed-10-november-2026).

### 14 November 2026 — Spec073 design: overdue and stalled work observation (owner decisions D1–D4)

The owner approved four decisions for the frozen [overdue and stalled work observation](specs/073-overdue-stalled-work/spec.md) design. **D1:** technical administrators may see household-wide state derived from members' private reminder, notification, filing and approved-job records, as queue-level states only (no counts, ages, owners, scopes, records, ids or per-item details); the residual risk that repeated reloads can reveal approximately when, and in small households possibly whose, item became due is accepted, and audit records but does not prevent such probing. **D2:** a fixed 120-second grace period applies to the observer only; workers are never delayed, and the measurement assumes a non-decreasing application clock. **D3:** migration 0038 classifies `operations.work_status` as `operations_read`, keeping the seven-category audit summary shape. **D4:** queues whose workers are not deployed in the default Compose stack may show overdue, and the view must state that it is not a worker-health check. These decisions approve the documented design only: they do not authorize implementation, expand scope, or change any requirement, priority, acceptance criterion or gate status.

### 15 November 2026 — Spec074 (recovery-set manifest): Phase B acceptance, two acknowledged interpretations, Phase C design-only authorization

The owner decisions that fixed the [frozen specification](specs/074-recovery-set-manifest/spec.md) (O1a to O9 and the related decisions of its section 10.1; frozen on 14 November 2026) are recorded there and are not restated here. This entry records later owner decisions that the frozen specification cannot carry.

**Phase B acceptance (15 November 2026).** The owner formally accepted the synthetic-only Phase B implementation of spec 074, merged in [PR #40](https://github.com/LYF-FC/local-assistant-core/pull/40) (merge `47b949e`). The acceptance is bounded to that synthetic-only scope: it is not acceptance of Gate 11, MVP-05 or any other gate, it is not independent verification and it is not a recovery-readiness or RPO/RTO claim. The independent-verification record at an exact `main` revision remains outstanding.

**Two implementation interpretations, explicitly acknowledged and accepted by the owner (15 November 2026).**
1. The section 3.4 / section 7.3 discrepancy: the implementation preserves the closed section 7.3 output schema and reports only the first violation; it adds no count field and no repeated reason codes.
2. The stale-temporary-link interpretation: if temporary-link removal fails after publication but the directory fsync confirms durability, the result is `published_durable` with `stale_temporary_present`; the resulting set remains unverifiable until the temporary link is removed.

The frozen specification is not edited; [docs/RECOVERY_SET.md](docs/RECOVERY_SET.md) documents both.

**Phase C design-only authorization (15 November 2026).** The owner authorized design and preparatory work only for Phase C (key custody, expected-hash governance, retention and forgetting, capacity, key-generation requirements). This does not authorize Phase C implementation, key-management or key-generation tooling, generating, provisioning, storing or rotating a real key, creating or operating a real recovery set, operational recovery or restore, connecting to the NAS or any production storage, running measurements or synthetic-key test runs, or any migration, schema or configuration change. Proposals and designs are not decisions: each deferred matter (O1b, O2 retention, O5 governance, O8 dump ceiling, O9) stays deferred until the owner decides it. This entry changes no requirement, priority, acceptance criterion or gate status; Gates 6, 10 and 11, OPS-09, OPS-10 and MVP-05 are unchanged. The authorized Phase C design/preparation package was delivered as documentation-only PR #42 (merge `b081c12`): five reviewable draft documents and a blank independent-verification template. Their merge records delivery of drafts only; it does not approve any proposal, complete C1–C5 implementation/measurement tasks, satisfy independent verification, or authorize implementation or operations.

### 15 November 2026 — Spec074 Phase C: implementation of the non-operational portions authorized

On 15 November 2026, after the Phase C design drafts merged ([PR #42](https://github.com/LYF-FC/local-assistant-core/pull/42)), the owner explicitly authorized implementation across the five Phase C workstreams (C1 key custody, C2 expected-hash governance, C3 retention and forgetting, C4 capacity validation, C5 key-generation requirements) as one coordinated batch. It extends the design-only authorization recorded in the entry above (same date) for the non-operational portions only. The authorization excludes, and the owner retained as prohibited: generating, provisioning, storing, rotating or activating a real recovery key; creating or operating a real recovery set; real recovery or restore; NAS or production-storage access; capacity measurements and large-data runs; synthetic-key test runs for governance or capacity; key-generation or key-management tooling; migrations, schema or configuration changes outside the approved plan; claims of operational readiness or independent verification; promotion of Gate 6, Gate 10, Gate 11, OPS-09, OPS-10 or MVP-05; and merging any pull request. Proposals and designs remain proposals and each open owner decision (O1b, O2 retention periods, O5, O8 and the dump ceiling, O9) stays open until the owner decides it; independent verification remains a separate prerequisite. The implemented scope is described in [docs/RECOVERY_PHASE_C_IMPLEMENTATION.md](docs/RECOVERY_PHASE_C_IMPLEMENTATION.md). It was delivered and merged in [PR #43](https://github.com/LYF-FC/local-assistant-core/pull/43), merge commit `708e8134098846a40e0c49cae5a954913aef9fdb`, on 15 November 2026. Merge records delivery only: it is not independent verification, owner acceptance of Phase C, completion of C1–C5, or operational authorization. This entry changes no requirement, priority, acceptance criterion or gate status.

### 16 November 2026 — Spec074: T25 second-scenario expected code reconciled with the written verification order

On 16 November 2026 (Europe/Paris) the owner explicitly decided, by their own instruction, to retain the existing verification order of the [frozen specification](specs/074-recovery-set-manifest/spec.md): the key's installation binding is checked **before** the key references and the MAC verification. For T25's second scenario (installation A's key and fingerprint presented with installation B's manifest) the expected rejection is **`key_installation_mismatch`**, with the states of the section 2.5 row "Key bound to a different installation than the manifest declares" (authenticity invalid; integrity, expectations and freshness not evaluated; exit 1).

The precedence was already specified: section 2.5 (its combinations row), section 6.2 (which states this code for exactly this shape) and section 7.2 step 3 all place the binding check first, as does T17. T25's expected column, which listed `manifest_authentication_failed` or `manifest_key_reference_mismatch` for the second scenario, was inconsistent with them. The conflict was found while mapping the tests to the criteria and recorded as unresolved in the [traceability appendix](docs/RECOVERY_INDEPENDENT_VERIFICATION_TRACEABILITY.md) and in [PR #51](https://github.com/LYF-FC/local-assistant-core/pull/51); the owner then decided it as stated here.

Effect: the second-scenario expected code in the spec's T25 row is corrected to `key_installation_mismatch` (the first and third scenarios and every other row are unchanged) and the correction is recorded in the spec as a separately labelled post-freeze clarification. The original freeze (14 November 2026, the content of commit `f903237a69e6e2eeeef8b057abef3fc618a27630`) is not rewritten or re-dated and this is not a new freeze; the current text is that revision plus this one correction. **Implementation behavior is unchanged:** the verification order is retained, nothing in the runtime changes, and the existing test `test_t25_cross_installation_substitution` (merged in PR #51 as `28a2d79`) already asserts this exact outcome.

This decision does not authorize runtime changes, acceptance of any criterion or gate, operational activity, or the closure of any other requirement. Independent verification of spec 074 and the Phase C owner decisions (C1 to C5) remain open, and no register, gate or acceptance status changes.

### 17 November 2026 — Spec074: bounded metadata-only exception for the stage-1 overlap pre-check

On 17 November 2026 (Europe/Paris) the owner explicitly approved this bounded exception: after every required argument is present and every argument shape is validated, the tool may perform filesystem metadata checks solely to detect overlapping paths and aliases before reading file contents.

**Resolves** the specification-conformance finding recorded in the [traceability appendix](docs/RECOVERY_INDEPENDENT_VERIFICATION_TRACEABILITY.md) and [PR #53](https://github.com/LYF-FC/local-assistant-core/pull/53): the [frozen specification](specs/074-recovery-set-manifest/spec.md) section 2.5 described stage 1 as "no file access" and listed `paths_overlap` among the stage-1 codes, while the implementation's overlap check makes metadata calls (16 `os.lstat` measured for a manifest inside `SET`). The finding was open and no interpretation had been adopted; this decision adopts the exception below and no other.

**The permitted operations, from the implementation (`backend/app/recovery_set/cli.py`, `_spellings`, `_same_existing_file`, `_overlaps`):** the lexical normalization of each supplied path (no file access); symlink resolution by `os.path.realpath` (`lstat` and `readlink` of path components); and a same-file comparison of the key and the manifest or output path (`os.stat` and `os.path.samestat`). An overlap rejection remains `paths_overlap`, exit 2, with all four states `*_not_evaluated`.

**Preserved, unchanged:** zero filesystem access when rejecting a missing or malformed argument shape or a parser error, including when the supplied paths would overlap; no content read, directory-content enumeration, write or publication during overlap checking; the symlink-resolved and same-file overlap protections; the no-follow protected opens, single-link checks, rejection behavior and the documented race limitation (the pre-check names paths as they are at that moment). The exception is not a general exception for stage-1 file access and not a statement that metadata access is never file access. The lexical-only alternative that had been proposed is **not** adopted, and no runtime change was made.

**Effect:** the specification carries a separately labelled post-freeze clarification (sections 2.5, A5 and the overlap sentence of section 7.1; the head-of-document note). The original freeze (14 November 2026, `f903237a69e6e2eeeef8b057abef3fc618a27630`) and the 16 November 2026 T25 correction are not rewritten or re-dated; this is not a new freeze, and the current text is that revision plus the two recorded clarifications. Focused tests were added to hold the implementation to the exception.

This decision approves the wording only. It is not independent verification and not acceptance of A5, T36 or any criterion or gate, and it authorizes no operational activity, key or recovery-set use, capacity measurement, restoration or NAS/production access. Independent verification of spec 074 and the Phase C owner decisions (C1 to C5) remain open, and no register, gate or acceptance status changes.


### 18 November 2026 — Defer experimental frontend tooling replacement until the first minor release after MVP

The owner directed: set this work aside from the MVP, record it clearly, fix it in
the next minor version after MVP, and resume the MVP. This decision schedules the
experimental frontend tooling replacement and its temporary picomatch-patch route
for the **first minor release after an accepted MVP**. No numeric release version
or date is assigned. It does not remove a user-facing feature from the eleven MVP
gates, defer Spec 074's recovery requirements, or approve the incomplete patch.

The deferred engineering work includes completing or replacing the PR #55 temporary
patch, migrating Vite/Vitest to an alternative toolchain, the remaining unit-test
migration, development HMR parity and browser-tooling remediation. The one-file
esbuild/Node trial is bounded feasibility evidence only; it is not an adopted
architecture or whole-suite replacement. PR #54's Spec 074 clarification and tests
remain separate recovery work, not part of this deferral. Neither PR is closed,
merged, marked ready or accepted by this decision.

The security finding is not resolved or waived. The existing full audit, CI scope
selection and aggregate gate remain mandatory and unchanged. Deferring the
migration does not turn failed CI into a pass or authorize an MVP release with a
failed required check. A separate reviewed resolution is still needed before
blocked runtime changes can merge or MVP readiness can be established; no release
exception is granted here. Do not split runtime/test changes into documentation
PRs to avoid the failing job, relabel a package, omit development dependencies,
lower the audit threshold or suppress the advisory.

The immediate work focus resumes **Spec 074's existing MVP scope**, beginning with
its owner-decision/reviewer packet and pending independent document review. Spec
075 restore-contract planning follows that bounded closure work; no restore
implementation or operation is authorized here. The full longer-term proposed
priority order is not approved by this narrower instruction.

[PROJECT_MASTER.md](PROJECT_MASTER.md) reflects this scheduling decision. The
[resumption packet](docs/MVP_RESUMPTION_PLAN.md) records the post-MVP follow-up and
the next non-operational MVP work. No frozen specification, acceptance procedure,
gate/register/task checkbox, verification result or operational authorization
changes. C1–C5 remain open; real keys, sets, measurements, NAS access and restoration
remain separately gated.


### 18 November 2026 — Owner authorizes resuming implementation; advisory withdrawal makes an exception unnecessary

After the deferral entry above, the owner explicitly changed the earlier
instruction and authorized bypassing the blocking audit finding as needed to
resume implementation, including the needed actions on PRs #54, #55 and #56.
This later instruction supersedes the earlier prohibition on a narrowly reviewed
exception for that finding; it does not accept a gate or authorize operations.

Before activating an exception, a fresh check found that GitHub had marked
[GHSA-fc5q-39xc-vjpf](https://github.com/advisories/GHSA-fc5q-39xc-vjpf) **withdrawn
on 18 November 2026**. Two actual full `npm audit --audit-level=high --json` runs
on the unchanged main lock reported **exit 0 and zero findings**, including one
with a fresh cache and `--prefer-online` against `https://registry.npmjs.org/`.
Picomatch remains 4.0.7; no dependency was relabelled or updated. Withdrawal and a
zero-finding report are not evidence that the observed matching behavior was fixed.

Therefore **no audit exception is activated**: keep the original full audit,
threshold, workflow selection and aggregate gate unchanged. The authorized but
unneeded exception prototype is not part of the delivery. This approval is not
a standing blanket waiver for unrelated or future findings; those retain their
ordinary review and required-check boundaries.

The owner authorizes closing the incompatible PR #55 **without merging** its
patch, completing and merging PR #56's documentation reconciliation after its
checks, and refreshing PR #54 against updated main and merging it only after
fresh required CI passes. No unattended auto-merge is enabled. The tooling
migration remains deferred to the first minor release after MVP; the original
release numbering remains unassigned.

The earlier failed CI remains attributed to its original run. Fresh passing
results must be read on the actual refreshed head; no result is inferred from
withdrawal alone. Implementation can resume through the normal gates when those
checks pass. No frozen specification change is included here, and no independent
verification, MVP/Phase C acceptance, capacity measurement, real-key/set use,
NAS/production access, restoration or private-data adoption is authorized.


### 18 November 2026 — Spec074: C1–C3 design, C4 planning and C5 manual-ceremony requirements approved

The owner explicitly approved the C1–C3 design recommendations, C4 planning only
and C5 manual-ceremony requirements, and instructed recording the decisions and
merging PR #57 while keeping acceptance and operational statuses unchanged.
The approval refers to the worksheet and recommendation summary prepared from
main `1c94e445db3dcc74a0133813b35300d205a64380`; this entry is the authoritative
record of that bounded approval, not a human-verification or operational record.

- **C1 design approved:** encrypted removable-container baseline on a supported
  POSIX filesystem; physically separate primary/recovery copies; separate
  custodians and independent fingerprint/hash-record keeper; temporary operator
  access. Both symmetric-key holders can forge HMACs: separation is procedural.
  Actual people/media/locations/hosts, presentation and residue controls, session
  details, intervals and compromise/rotation procedures remain unassigned or
  unresolved. No degraded arrangement is implicitly approved and no custody is
  activated.
- **C2 design approved:** option A witnessed initial recording as the baseline;
  option B may be an optional later comparison by an existing key holder. That
  later comparison is not independent HMAC verification. Independently held,
  append-only/superseded records remain distinct from keys/sets/verifier hosts.
  No new keyless tool or additional holder is selected. Detailed assignments,
  storage/update/dispute rules and any option E process remain unresolved.
- **C3 design relationships approved:** copy inventory; co-retirement of a
  manifest and its set; expected-hash records retained while governed manifests
  remain; fingerprints/old keys retained while needed for authentication; deletion
  evidence referencing sets rather than forgotten object identifiers. Every actual
  lifetime, expiry trigger, early-purge promise, destruction authority and evidence
  method remains unresolved. Key destruction is not erasure. Older non-Work sets
  are not safe to restore merely because they verify; reconciliation remains open.
- **C4 planning only approved:** the bounded future-authorization sheet may be
  used to prepare explicit resource budgets, environment, synthetic-fixture/key
  permissions, procedures and stop conditions. No campaign, synthetic-key run,
  large-data test, interruption/disk-full experiment or measurement is authorized.
  Numeric budgets and the real operational ceiling remain undecided; 64 GiB is
  unapproved. Small injected-limit M5 logic is not capacity evidence. No staging
  or restore measurement is authorized.
- **C5 manual-ceremony requirements approved:** use the documented manual route
  and the existing KG-1–KG-11 requirements as the requirements baseline; no
  dedicated key-generation tool is commissioned. Detailed procedure and evidence
  remain to be prepared/reviewed. This approves requirements, not execution of a
  ceremony, key generation, provisioning or key-management operations.

The [worksheet](docs/SPEC_074_OWNER_DECISION_WORKSHEET.md) and master distinguish
these approved design/planning choices from the remaining fields. C1–C5 remain
unchecked. Independent human review, Phase C/Spec 074/MVP acceptance, real-key/set
use, custody activation, capacity/ceiling evidence, NAS/production access,
restoration and private-data adoption remain unchanged and separately gated.
No frozen specification, manifest format, runtime, dependency, migration or CI
policy changes. PR #57 may merge after its updated documentation checks; no
unattended automerge is enabled. Spec 075 implementation is not authorized here.


### 19 November 2026 — Prepare C4 measurement and manual-ceremony drafts only

The owner authorized agents to prepare a concrete C4 measurement proposal and a
manual-ceremony procedure in a draft PR. The instruction explicitly excludes
running measurements, generating keys, changing acceptance or operational
statuses, and merging. This is preparation authority only; the 18 November
C1–C3 design, C4 planning-only and C5 manual-requirements approval remains the
baseline. No proposed numeric budget, execution method, environment, campaign or
ceremony is approved by publication or review of these drafts. Outstanding human
verification, C1–C5 task states and all operational restrictions remain unchanged.

### 19 November 2026 — Spec075 first synthetic staging and restored binding slice authorized

The owner subsequently authorized the first bounded Spec 075 contract and implementation, disposable PostgreSQL validation and preparation of a draft PR. The [first-slice contract](specs/075-synthetic-recovery-staging/spec.md) limits work to synthetic dump-only private staging/verification, immutable verified-byte handoff into an isolated restore target, and fail-closed binding of actual restored installation singleton/Alembic head to explicit trusted expectations. Internal helpers and the existing guarded engineering drill may be extended; no general operational restore CLI is authorized.

Normal synthetic test keys and synthetic fixtures are authorized only as necessary for this engineering slice and its disposable tests. This is distinct from the real/manual key ceremony, which remains unauthorized. There is no C4 measurement/capacity campaign, real key/set, private-data adoption, NAS/production access, operational recovery, release/deployment or automatic merge permission. No new migration, schema or application permission change is included.

Non-Work older-backup forgetting reconciliation is not implemented by this slice. Every result remains quarantined and ineligible for release/use; a structurally bound synthetic restore is not complete recovery or permission to use an older backup. Archive installation, credential/configuration/model recovery, clean-host independence and RPO/RTO remain later scoped work. Spec 074 Phase C tasks and independent verification remain open. This advances a separately authorized engineering slice without declaring Spec 074 or the whole of Spec 075 complete, changing any gate/status/acceptance or waiving normal quality/CI review. Integration and evidence belong in [PROJECT_MASTER.md](PROJECT_MASTER.md) and the [convergence record](specs/075-synthetic-recovery-staging/convergence.md), not an inferred outcome of this decision.


### 20 November 2026 — Run isolated picomatch research in parallel without blocking MVP delivery

The owner agreed to leave the current picomatch dependency and matching behavior unchanged for the MVP, while commissioning a separate, research-only Claude workstream to investigate a safe and compatible resolution. In parallel, the MVP critical path continues through the existing Spec 074 independent-verification work. This formalizes two independent workstreams; it does not reopen PR #55 or revise the 18 November post-MVP tooling deferral.

**MVP critical path.** Continue the existing Spec 074 review using the already-prepared exact-revision human-review handoff. Refresh all evidence against the actual current `main` revision, identify which historical observations remain applicable and which must be rerun, and obtain appropriate exact-head full-coverage CI evidence. Keep AI-assisted source/test inspection distinct from the human reviewer's own findings and sign-off. Do not create a duplicate reviewer handoff. Do not begin a new implementation batch or promote a gate/status merely because evidence has been refreshed; first resolve the existing review and then reassess the next MVP scope from reconciled `main`.

**Picomatch research stream.** Research must run in an isolated branch, worktree, sandbox or equivalent environment separate from active MVP work. It is non-blocking and research-only: no changes to `main`, active MVP branches, production, package manifests/lockfiles, dependency versions, audit thresholds, CI workflows, required checks or MVP schedule. No PR, cherry-pick, merge, deployment, dependency update, waiver or implementation is authorized. A candidate or recommendation is a report, not permission to implement it. If no candidate meets the acceptance criteria, report that no viable solution was found rather than forcing a patch.

A credible candidate must demonstrate compatibility with the repository's existing valid matching behavior (including the regressions exposed by PR #55), adversarial ReDoS resistance, bounded performance under representative and adversarial inputs, and maintainability/provenance including upstream support or a sustainable patch strategy. The research report must include reproducible source revisions, exact patches/prototypes confined to the isolated environment, baseline and candidate test corpus/results, adversarial cases and timeouts, performance methodology/results, dependency provenance, limitations and a recommendation. A candidate is not acceptable based only on passing a narrow reproduction or on an advisory status change.

If research uncovers credible evidence of a material security vulnerability affecting the currently deployed application, notify the owner immediately with evidence and scope. Otherwise, findings remain on the deferred, non-blocking track. Research cadence and persistence depend on the capabilities of the configured Claude environment; no indefinite background execution is implied by this decision. If persistent or scheduled execution is unavailable, report that limitation and operate only in explicitly initiated research sessions.

The [picomatch research protocol](docs/PICOMATCH_RESEARCH_PROTOCOL.md) and [MVP resumption packet](docs/MVP_RESUMPTION_PLAN.md) define the operating boundaries. This decision changes no dependency, runtime, frozen specification, acceptance criterion, gate/register/task checkbox, CI policy or operational authorization. It does not resolve the matching issue, approve a patch, or alter the first-minor-release-after-accepted-MVP deferral.

### 22 November 2026 — Approve the MVP-01 synthetic invoice journey and Mac-local rehearsal

The owner approved one bounded journey and local rehearsal scope: a synthetic adult signs in privately on desktop/mobile, reviews an agenda, imports the exact same provided invoice `.eml` twice without duplication, reviews the source, asks an authorized cited question, schedules an in-app reminder, reviews invoice fields and a logical filing plan, separately authorizes the exact plan for a **synthetic metadata destination**, sees execution status/history and resumes after a controlled application/worker restart with preserved records and no duplicate effect. After the independent A5 validation contract was finalized, the owner authorized implementation by the Lead Engineer on the dedicated branch `work/mvp01-invoice/a3-implementation`.

Scope boundary: synthetic data only on the owner's Mac and local Docker; an opt-in durable synthetic filing collaborator for the rehearsal worker (a marked metadata ledger on a Docker named volume — filing identity, logical path, SHA-256 and size, never invoice bytes and never a real filesystem or NAS result); browser request/status/history controls over the existing exact-revision filing API; an owner-runnable rehearsal interface. Architecture is chosen proportionately with stated limits; no sidecar service is approved. Excluded: live providers, private records, a real destination, payments, outbound AI, operational recovery, capacity/key ceremonies, a generic approvals redesign, semantic search, deployment and production access. No security protection, role grant, trigger, rate limit or clock is changed.

The owner's authorizations on 22 November 2026 were separate and sequential: first the implementation and local synthetic checks; then, after the independent A5 contract, the local implementation commits (no push); then, separately, the owner authorized pushing the branch and opening one pull request against `main` (authorization only; this entry, as originally written, asserted no push or pull request had occurred; see the dated merge record below). Merging, auto-merge, force-pushes, CI exceptions, release, acceptance of any gate beyond the accepted scope below, host trust changes and real-world activation remain the owner's and are not authorized by any of this, and none of it is evidence of any other approval. The historical Spec 074/075 decisions and the pending Spec 074 review are preserved and not displaced.

**Acceptance (22 November 2026).** The owner personally ran the journey on their Mac and accepted the *MVP-01 synthetic invoice journey*: environment = local Docker Compose project `local-assistant-core-mvp01-owner`, commit `17628594e037397ad013333b5e6dc785757aa8c7`, synthetic data only; scope = the [spec 076](specs/076-mvp01-synthetic-invoice-journey/spec.md) journey with a **simulated** filing destination (metadata ledger), a **simulated** answer model and a **simulated** calendar; restart evidence = container restart and SIGKILL of the application and workers only. Not covered: a host reboot, a real destination or NAS, a real model or provider, clean-host recovery, MVP-03/Gate 7 real-destination evidence, Gate 11, the whole MVP and every other gate; none is promoted. **Re-confirmation (22 November 2026):** the owner re-confirmed the acceptance for commit `193ccb865eaa63cb85b408b734778ad2629fa920` (the head of pull request #77 at that time) after trying, on their Mac stack rebuilt from that commit, the filing-plan suggestion, the reminder preferences and the filing panel after sign-in. The other journey steps were tried by the owner on `17628594e037397ad013333b5e6dc785757aa8c7` and that acceptance for them stands. The environment, the simulated parts, the restart evidence and the not-covered list are unchanged. Any commit after `193ccb8` (the record commit that contains this text) changes documentation or printed text only and is not separately accepted. CI evidence lives in the pull request metadata, not in this repository. Implementation, integration, testing, verification and acceptance remain separate facts (see [PROJECT_MASTER.md](PROJECT_MASTER.md)). See the [contract](specs/076-mvp01-synthetic-invoice-journey/spec.md) and the [owner rehearsal guide](docs/MVP01_OWNER_REHEARSAL.md).

**Merge record (22 November 2026; factual, no new decision).** Following the owner's push-and-pull-request authorization above, pull request #77 was opened and merged by the owner on 22 November 2026 at merge commit `2a5a0cde92f3f4cfdaf12b53f442948989c267b2` (head `e631be90cbc65de4c586ac5a55614008b6dc60c0`). The text above is preserved as the record at the time it was written: statements there that no push or pull request existed, or that #77 was open, are superseded by this line. The merge changes the *integration* fact only; the acceptance scope and its not-covered list are unchanged and no gate is promoted.

### 22 November 2026 — Approve the next MVP-01 journey ("The bad-connection day") in its recommended form and allow a new batch before the Spec 074 review is resolved

After the owner accepted the synthetic invoice journey (spec 076) and merged it, the Journey Architect recommended one next journey and the owner approved it in its recommended form with these answers (the owner confirmed them to A1 on 22 November 2026):

- **Journey and scope.** One synthetic household adult has a normal day on phone and Mac while the simulated answer model is stopped, the synthetic calendar source is offline and the synthetic filing destination is unreachable, and a second synthetic invoice arrives anyway. The day stays usable (agenda with honest staleness and no free-day claim; reminders still fire without a model; an explicit "assistant unavailable"); the invoice's filing request visibly waits with a plain reason and is neither lost nor shown as failed; the waiting state survives a SIGKILL restart; when the outage ends the invoice is filed exactly once with no duplicate; and the second synthetic adult never sees the first adult's records. It reuses the accepted spec 076 stack (single named project `local-assistant-core-mvp01-owner`) and is a second, separate journey, not a change to the accepted one.
- **Smallest slice.** A second synthetic invoice fixture; one owner-runnable outage on/off composed from existing controls; owner-readable reason text and honest wording for a waiting/unknown filing, an unavailable assistant and a stale calendar; clear behaviour when the answer service is actually stopped; a live peer-side negative check; a rehearsal guide section. **No migration, no new service, no new filing state and no change to spec 069 semantics** (reason text only).
- **Excluded.** Destination capacity exhaustion; real Wi-Fi/DNS fault injection by tooling (turning the Mac's Wi-Fi off is an optional action only the owner performs); the optional technical-administrator ("admin hat") steps and any new grant; host reboot; clean-host recovery; real calendar, notification, model or mailbox providers; NAS; payments; outbound AI; semantic search; a generic approvals redesign; multi-stack concurrency; scheduled alerting. Everything stays simulated and nothing leaves the installation.
- **The 20 November constraint.** A new implementation batch may start before the Spec 074 independent review is resolved. This answers the 20 November decision ("Do not begin a new implementation batch … first resolve the existing review") **for this batch only**: the Spec 074 review remains pending and is not displaced, and no Spec 074/075 operational restriction, gate or status changes.
- **Acceptance.** The owner will decide acceptance personally after trying the journey, naming the environment and scope; the acceptance wording is not pre-approved here.

This authorizes specification, validation design, implementation and local synthetic checks by the Lead Engineer on a dedicated branch (committing, pushing, opening or merging a pull request, and accepting any gate remain separately owner-authorized) and does not authorize a live provider, private data, a real destination, outbound AI, a model choice (none is recorded in this repository) or any security-control change. Implementation, integration, testing, verification and acceptance are separate facts and none exists yet for this journey; see [PROJECT_MASTER.md](PROJECT_MASTER.md).

**Acceptance (23 November 2026; recorded as a fact after the owner's trial, no new decision).** The owner followed the agent-prepared 10-step trial script on their own Mac and accepted the *spec 077 "bad-connection day" journey*: environment = local Docker Compose project `local-assistant-core-mvp01-owner` (database `butler_test_mvp01_owner`, `https://localhost:18444/`), installed revision `2cd4ecec8c4d3221c5a9b0ccbecedd8e59622648` (the head of pull request #84 at that time), synthetic data only; scope = the [spec 077](specs/077-mvp01-bad-connection-day/spec.md) journey over a **simulated** outage, a **simulated** answer model and calendar and a **simulated** filing destination; restart evidence = SIGKILL of the application and workers only. Observed: the briefing with the offline calendar stayed honest, the assistant was reported as unavailable, the reminder was delivered once, the second invoice was imported twice and its filing waited as Unknown, two SIGKILL restarts produced no second effect, and after the outage was ended the invoice was filed once after about 15 minutes (ledger effects 1 to 2) with the replay and answer checks matching. Not covered: a real network failure, a real model, calendar or provider, a host reboot, clean-host recovery, a NAS, MVP-03/Gate 7 real-destination evidence, Gate 8/MVP-04, MVP-01 as a whole and every other gate; none is promoted. It does not extend the spec 076 acceptance, says nothing about Spec 074, a model choice or real integrations, and any commit after `2cd4ece` is not separately accepted. Pull request #84 was subsequently merged by the owner on 23 November 2026 at merge commit `7d56324e133aa150d0bb9da1f5f56963a7c013c9`; the acceptance above was given at the PR head `2cd4ece` before the merge and is not an acceptance of the merge commit. Implementation, integration, testing, verification and acceptance remain separate facts (see [PROJECT_MASTER.md](PROJECT_MASTER.md) and the [convergence record](specs/077-mvp01-bad-connection-day/convergence.md)).

### 22 November 2026 — Consider the Spec 074 independent-review workstream done; no Hermes/model decision

The owner decided, in their words to A1, "Let's consider Spec074 done." This closes the Spec 074 independent-review workstream as an open item for **planning purposes**: the 20 November 2026 decision made that review the MVP critical path and said not to begin a new implementation batch until it was resolved (the owner had already allowed one batch to start before it was resolved, in the entry above). That constraint is now moot.

What this decision is not: it is the owner's decision, **not independent human verification evidence** — no new reviewer sign-off exists in the repository and none is claimed. It does not accept Gate 11 or MVP-05, does not change any recorded implementation, integration, testing, verification or acceptance status of Spec 074 or Spec 075, and does not lift any operational restriction (real keys/sets, custody, capacity, NAS/production access, restoration, private-data adoption). Evidence that is missing stays recorded as missing in [PROJECT_MASTER.md](PROJECT_MASTER.md). If the owner meant something broader or narrower, this record is to be corrected by a later owner decision.

The owner also set aside any model choice for now ("Forget about Hermes for now, we'll research the best model when the time will come"): no model is selected, no model research is commissioned by this entry and the existing [model research contract](docs/LLM_RESEARCH.md) is unchanged. The master's "proposed — awaiting owner confirmation" priority list remains unconfirmed; only the owner can confirm it.

### 24 November 2026 — Approve the next MVP-01 journey ("The paper invoice"): forwarded PDF and scanned invoices read by real local engines on synthetic bytes

After the owner accepted the spec 076 and spec 077 synthetic journeys, the Journey Architect proposed three candidates and the owner chose candidate A ("Go with A"), asked for a feasibility check of the local PDF/OCR path, and, after its result, approved the three open points ("Yes to all three"). This entry records those approvals as decisions; it implements and accepts nothing.

- **D1 — Journey and scope.** One synthetic household adult forwards invoices as PDFs: a text PDF and a scanned (image-only) PDF. Butler reads them locally with the **real** Poppler text extraction and Tesseract OCR engines on **synthetic bytes**, shows what it found and what it is unsure of, the owner corrects or leaves fields Unknown, and the invoice is filed once through the existing path with the original untouched and traceable. The filing destination stays the **simulated metadata ledger** of specs 076/077 (no invoice bytes, no real destination, NAS or folder). No model, no real mailbox.
- **D2 — Rehearsal stack.** The optional local PDF/OCR worker (no network) may be added to the Mac-local rehearsal stack as an explicit part of the rehearsal, and two **generated synthetic** PDF fixtures may be created (one text, one scanned with at least one deliberately hard-to-read field; at most 2 OCR pages).
- **D3 — Unknown is not zero.** The journey may file an invoice whose total is Unknown, and it must say so explicitly ("Unknown is not zero").
- **D4 — Original.** The journey includes a way to view the original in the browser, not only to download it.
- **D5 — Honesty requirements in scope.** A document with no text suggests running OCR; an unavailable parser says it is offline, that the original is kept and what to do; OCR output states that a line can be missing; the document list shows an extraction badge; owner commands stop and start the PDF worker; the PDF worker is added to the SIGKILL list of the restart command.
- **D6 — Restart evidence.** Container restart and SIGKILL of the application and workers (now including the PDF worker) only; a host reboot is excluded.
- **Excluded.** A real destination, NAS or folder; a live mailbox; handwriting and photos; multi-attachment and HTML mail; model-assisted extraction; payments; more than two OCR pages; any claim about OCR accuracy; real invoices or letterhead; archive-to-disk unless the owner asks; any promotion of Gates 6, 7 or 8, which the journey may advance as evidence only.
- **D7 — Failed extraction attempts.** The backend behaviour is left unchanged: a failed or unavailable extraction or OCR attempt keeps creating a new document version and resets review (changing that would be a spec 052 decision, outside this journey). The journey documents that each click while the PDF worker is down adds a version, and the Lead Engineer may propose a UI-only guard if it is cheap.
- **D8 — First rebuild.** The first rebuild that pulls base images (time and network use on the owner's Mac) is acceptable.
- **D9 — Stack.** The trial uses the **same** Compose project `local-assistant-core-mvp01-owner` with a rebuild and data preserved, not a reset.
- **Not decided here (open, for the owner or the lead engineer to settle later).** Whether the trial repeats the optional owner-performed Wi-Fi-off step, and the acceptance wording, which the owner gives personally after trying the journey, naming environment and scope. Other points raised by the agent verifier (how to signal silently dropped OCR lines, state-based rather than exact-text tests, extra spec 052 states in unit tests only) are recommendations the owner has not individually confirmed and are not decisions.
- **Facts recorded for accuracy.** The PDF worker runs under Docker's **default** seccomp profile with an in-process libseccomp guard applied to each Poppler/Tesseract child, not a custom Docker seccomp profile. The agent feasibility run (A5, 23 to 24 November 2026, at `8837cad13a413c7137b668f97d570fd783f56b12`) used a patched disposable stack with its own project name, ports and subnet, not the owner stack; it is feasibility evidence only (compose composition, build, health, one text PDF and one scan through extraction, OCR and the existing filing path via the API, with panels read in a browser), not verification of delivered work and not acceptance. It also found that one deliberately blurred line vanished from the OCR text without a warning while the status stayed ready (hence D5).

This authorizes specification, validation design, implementation and local synthetic checks by the Lead Engineer on a dedicated branch (committing, pushing, opening or merging a pull request, and accepting any gate remain separately owner-authorized) and does not authorize a live provider, private data or real invoices, a real destination, outbound AI, a model choice (none is recorded in this repository) or any security-control change. Implementation, integration, testing (beyond the feasibility evidence above), verification and acceptance are separate facts and none exists yet for this journey; see [PROJECT_MASTER.md](PROJECT_MASTER.md).

### 24 November 2026 — Butler Code: post-MVP scope only

The owner approved adding **Butler Code** to post-MVP scope, starting with a small side-project pilot and retaining **A1 — Project Orchestrator - ChatGPT** as external coordinator. The owner explicitly requested documentation of roles/boundaries, **no implementation**, and no distraction of Claude from MVP-01.

Butler Code refines retained WORK-07 project continuity, OPS-07/08 script maintenance/supervised repairs and CORE-07 scoped coordination. It names a future workflow rather than adding counted requirement references. It preserves all existing scope, MVP gates and post-MVP commitments; exact scheduling among later work remains unassigned. Begin only after an accepted Everyday MVP and a separately approved project/issue brief. A project such as spotdl is illustrative, not a selected target or access grant.

The [contract](docs/BUTLER_CODE.md) defines external A1 oversight and bounded future A2–A6 support. Start primarily with A3 implementing one approved issue, independent A4 review and A5 user-facing validation; use A2/A6 proportionately. The implementer cannot independently review/verify its own patch. Separate model calls or names alone do not prove independence. The owner retains scope, consequential actions and personal acceptance.

Authorization is documentation/planning only. No coding runtime, model, project, private data, tools, credentials, installs/downloads, benchmarks, cloud inference, publication, deployment or background automation is authorized. External ChatGPT coordination requires an explicit data-flow/interface contract before future private source/context could be shared. Hermes and per-task model research remain separate and confer no readiness or implementation permission. Implementation, model selection, benchmarking, human verification and owner acceptance remain pending. Current Claude work remains the approved MVP-01 journey; no new assignment is issued by this decision. Current planning/status is recorded in [PROJECT_MASTER.md](PROJECT_MASTER.md#post-mvp-scope-addition--butler-code-owner-approved-24-november-2026).

### 29 November 2026 — Benchmark and implement a local reasoning brain for supervised development help (bounded batch)

The owner approved benchmarking **and implementing** a real local reasoning model to help develop the remaining MVP, and said to start now. Provenance: the owner pasted the approval into the A1 — Project Orchestrator session; it is recorded here from A1's condensation of that text, relayed on 29 November 2026.

**Narrowed later the same day:** the M2 selection stage below is cancelled; see [the later entry](#29-november-2026--cancel-the-m2-model-selection-and-prioritise-mac-mini-readiness).

**Clarification, same day.** The owner then broadened the scope: the local model **co-develops Butler with Claude**, which is wider than diagnosis only. It was relayed the same way, and the text below reflects it.

**Supersession.** For this bounded batch only, this supersedes the research-only and model-selection-pending restrictions in earlier entries and in the [research contract](docs/LLM_RESEARCH.md). Outside the batch they stand.

**Outcome.** A usable local development-assistance command or interface: a bounded public or synthetic issue plus source and test evidence in; a grounded diagnosis, a proposed minimal patch, a validation plan and explicit unknowns out. As a bounded local co-developer it analyses an explicitly approved synthetic or public Butler issue, produces a patch in an isolated disposable workspace through a deterministic, narrowly allowed runner, iterates on real test results, exchanges minimal explicit task and evidence packets with Claude, and hands the exact diff and results to ChatGPT A1. It must demonstrate repair of a small reproducible issue (with independently executed tests), truthful failure and uncertainty, cleanup and cancellation, no access to household data, secrets or unrelated repositories, and no autonomous publication.

**Authority.**
- **ChatGPT A1** holds sole orchestration authority to check, review, guide and direct corrections to both the local model and Claude.
- The Claude A1 session is coordination relay and implementation manager under ChatGPT A1, not a second final authority.
- A4 independent review and A5 objective tests support ChatGPT A1's decisions and cannot self-accept. Reviews use actual code and tests, not agreement between two models.
- The owner keeps scope, final acceptance and consequential authorizations, including license acceptance, security changes, private data and publication.

**Boundaries.**
- No unrestricted shell, writes outside the disposable workspace, credential access, deployment, self-approval, automatic merge, autonomous publication or private data.
- Model-produced code runs only inside the isolated workspace, with no network, no host home or credential mounts, and bounded time and resources.
- This is a supervised development aid for the MVP. It is **not** [Butler Code](docs/BUTLER_CODE.md) as an unrestricted multi-project workflow or a side-project rollout, which stays post-MVP.
- It is separate from the exact-quote answer-selector contract (spec 053), which is not silently replaced.
- All local-model inference stays on the Mac. Only approved public, synthetic, minimal project material may be sent to external Claude or ChatGPT. Local inference cost is reported separately from Claude and ChatGPT cloud usage.
- No paid resources, product outbound AI, private records, broad model tool authority, security weakening or owner-stack configuration change. No cloud fallback.
- Official, free, licensed downloads (sequential, resource-bounded, reusing the cache), benchmarking and local integration are included; routine reversible work needs no further permission. A license that needs click-through, an account or gated acceptance may be accepted only by the owner.
- No push, merge, release or acceptance is authorized by this decision.

**Evaluation before results.** The benchmark and minimum quality and resource criteria are frozen before implementation and results: diagnosis, executable patch correctness, contradictory evidence and abstention, malicious repository instructions and a grounded FR/ES/EN scenario, using held-out synthetic fixtures, deterministic test-based grading, repeated runs and no model self-grading, with latency, time to first token, throughput and peak memory and swap measured with Butler running. Comparisons are bounded and sequential, with pinned model, digest, quantization, runtime and context. A measured winner is integrated only if it meets the floor; "no winner" is a valid result. No winner is chosen in advance, and the existing local Ollama tags are baseline inputs only. Integration includes cancellation, timeouts and budgets.

**Stages and hardware.** (1) 29 November to 1 December 2026: find the strongest practically useful reasoning and development model on the current M2 16 GB. (2) The owner expects a Mac mini M5 Pro 64 GB around 1 December: prepare the same benchmark and task suite and a swappable model interface for larger candidates, and run the larger comparison only once that host exists. M2 results are never extrapolated as proof for it. The target is useful co-development quality, not weight size or tokens per second. Measurements start on the current M2 MacBook Pro (16 GB) after checking the actual machine, free memory and disk. The planned Mac mini has 2 TB storage; target performance is not claimed before it is measured there, no swap-thrashing configuration is accepted, and a small M2 stopgap is not described as the best 64 GB model.

**Handoff.** One compact Git-backed handoff: exact base, head and paths, candidates and pinned identities, quality and resource measurements, winner or explicit no-winner, runnable demo, independent review, and checks, skips and limits. Human verification and owner acceptance remain pending. No unattended monitoring or persistence beyond actually running sessions is claimed.

**Priority.** This is the next priority, prepared independently from `main`; finishing the approved invoice-journey fixes remains first-class. It creates no MVP gate, changes no gate status and grants no acceptance. Current status is recorded in [PROJECT_MASTER.md](PROJECT_MASTER.md#owner-approved-next-priority-local-reasoning-brain-for-supervised-development-help--29-november-2026).

### 29 November 2026 — Cancel the M2 model selection and prioritise Mac mini readiness

The owner decided: "Let's forget about the small co-developer on my macbook pro M2, but prepare for the mac mini's arrival." Provenance: pasted by the owner from ChatGPT A1 text and condensed by the Claude A1 session, from which it is recorded here.

**Cancelled.** M2 benchmarking and selection, any further M2 scoring or model tuning, small-candidate downloads, attempts to make Hermes pass, and any new model download on the M2. This replaces stage (1) of the [earlier entry](#29-november-2026--benchmark-and-implement-a-local-reasoning-brain-for-supervised-development-help-bounded-batch) and the M2 measurement plan in it.

**Historical M2 facts.** Hermes and `llama3:8b` each failed the D1 development fixture at harness heads `619d53757f35bcb0d470bd795e1a4a29353395d5` and `7498161173a9f18a2b22910a95100e808ca8ba36`. These were engineering runs, not suite scores. Held-out scoring started and was stopped on the owner's instruction, with no verdict. There is no winner and no acceptance. The harness head `7498161`, the benchmark suite, the review findings and the evidence are kept for reuse; nothing is deleted.

**Priority now.** Readiness for a Mac mini M5 Pro (64 GB, 2 TB) expected around 1 December 2026: a reproducible Apple Silicon clean-host developer setup, build and test path; native local inference separated from the Linux application and test containers; verified dependency and runtime versions; portable scripts; a model-profile swap and smoke-test command; setup, benchmark and cleanup instructions with safe preflight and failure recovery. The same frozen tasks and quality bar apply; the evaluator changes only to remove demonstrated false-failure or truncation risks, before any candidate is scored, and is then re-frozen and reviewed. An existing Hermes transfer is an optional baseline only. Setup is fresh and synthetic: credentials, sessions, `.env` files, trust material and private keys are never copied, and transfer mechanisms are documented but never silently activated.

**Limits.** The Mac mini is not provisioned or tested, and nothing is claimed about it before it exists. The authority, isolation, data and publication boundaries of the earlier entry are unchanged. The owner keeps acceptance. No push, merge or publication is authorized by this decision.

### 29 November 2026 — Prefer implementation and reasoning quality over speed for the local model

The owner stated a preference for the best practical implementation and reasoning quality, even if much slower; overnight work is acceptable in principle and fast chat is unnecessary. Provenance: pasted by the owner from ChatGPT A1 text and condensed by the Claude A1 session. This is a preference and a **future design requirement**: it promises no implementation or budget, and authorizes no new run.

- The historical 600-second smoke-suite ceiling does not become the final selection ceiling. A separate, versioned quality-first long-task profile is to be designed **before** any new candidate scoring; the current frozen suite is unchanged.
- Ranking order: (1) independently verified correct multi-file implementation without regressions; (2) truthful evidence and uncertainty; (3) robustness; (4) A1 correction effort; (5) latency. Resource feasibility and explicit time, output and context limits remain, and truncated output is distinguished from model inability. Larger, slower or more thinking is not proof of quality.
- Any overnight mode runs only an explicitly started, approved issue, with bounded iterations, retries and deadline, resumable evidence, the isolated allowed runner, cancellation and a final diff for ChatGPT A1 review. No automatic publication, unrestricted shell, private data or standing automation.
- 30 to 60 minutes per task and 6 to 8 hours per batch are suggestions to validate, not configured limits or promises.

The Mac mini focus is unchanged and M2 model selection stays cancelled. No Mac mini benchmark has run, and no model is ranked or selected.


## 1 December 2026 — Prepare one synthetic local-folder invoice filing pilot

The owner directed the project to finish one useful feature before expanding scope, then authorized proceeding after the Mac mini restart in response to the dedicated synthetic test folder proposal. Prepare a disposable same-host trial for an actual openable export of a published synthetic invoice. The one destination is an unsynced test folder with explicit per-invoice authorization. Existing simulated filing approvals do not authorize any physical copy. The previously approved paper-invoice rehearsal retains its original scope. No real data, real inbox, NAS, synced root or owner-stack activation is authorized. This is a scope decision. Human verification and acceptance are separate.

## 2 December 2026 — Accept the Spec 081 synthetic local-folder pilot on the Mac mini

The owner stated, “I accept the Spec 081 synthetic local-folder pilot on the Mac mini based on the walkthrough.” This decision accepts the bounded synthetic pilot in disposable Mac mini Docker with one dedicated unsynced test folder. The Codex-operated walkthrough imported the published fixture twice with one document, approved the plan with zero file effects, filed once by separate exact request, opened the exact matching PDF from Finder, and replayed the request with no duplicate. A5's independent logical-restore drill is separate engineering evidence.

Accepted runtime: base `c85acd3974a08e5bcf252bf76fc9402e4c9200f7` with the local Spec 081 source pinned by the 38-file review manifest SHA-256 `d383d629042c2cc683cffd6ea67eadd24aa88b7a6fe3cd6082106d811515908d` before this documentation change. The owner accepted on agent evidence. Personal walkthrough, integration and formal exact-`main` reviewer verification remain pending. Gate 7, full MVP-01, live invoices, NAS, production use and physical snapshot recovery remain outside this decision. See the [project status](PROJECT_MASTER.md#first-usable-feature--synthetic-invoice-folder-pilot-1-december-2026).

## 4 December 2026 — Carry the local invoice drafting flow forward with a bounded model route (spec 082)

The owner's A3 assignment carries forward the approved local invoice-drafting flow and directs closing the Compose-to-local-Ollama gap in the bounded opt-in profile, if every existing privacy boundary holds: default off, no added general API egress, no cloud inference, no inbound publication, a digest-pinned local model and only the permitted local model calls, preferring a constrained route to a general-purpose bridge. Provenance: that assignment, recorded by the Claude A3 session.

Implementation choice made under that direction: an opt-in relay for those calls only, described in the [spec 082 contract](specs/082-mvp01-local-invoice-drafting/spec.md). Its container needs a non-internal network and so has network-level egress, limited by its code and not by the network. This residual is disclosed for review; no separate owner acceptance of it is recorded. Synthetic data only. No real invoice, production access, publication, commit, push or merge is authorized, and review, human verification and acceptance remain separate.

## 7 December 2026 — Carry spec 082 forward with its known limits, drafting off by default

On 6 December 2026 the owner approved in chat opening spec 082 as a draft pull request (PR #110). This supersedes the 4 December entry only where it says no commit or push is authorized.

On 7 December 2026 the owner stated in chat, “Yes, accept and finish, but comment the PR to explicit the limits. So I can review it again later with ChatGPT.” The accepted limits, with `BUTLER_INVOICE_DRAFTS_ENABLED` off by default, are:

- the local model did not reliably draft from synthetic text with several fields; manual review remains the path;
- the opt-in relay container has network-level egress, limited by its code and not by the network;
- the 12 second model deadline is close to the observed model timing and may report `unavailable` on a loaded host.

This lets the draft proceed to further review. It is not acceptance of an MVP gate, of a deployment or of real data, and it does not mark the pull request ready or authorize a merge.

## Recovery observation — spec 084, approved 8 December 2026

The owner asked Claude in chat to check this slice and approve it if correct; Claude checked and approved it under that request. Approved: the spec 084 view, migration 0041, and adding the single event `operations.recovery_status` to the `operations_read` category of the audit summary function, on condition that the database sets the observation time itself and that one kind cannot hold two rows at one time. A successful outcome is named `succeeded`. The view may be merged before any recorder exists. This authorizes no recorder or write role, and accepts no gate.

## Worker heartbeat — spec 095, approved 9 December 2026

The owner approved in chat, on Claude's recommendation after an independent review of the slice: the spec 095 view (PR #124), migration `0044_worker_heartbeats`, giving the runtime role INSERT, SELECT and UPDATE (no DELETE or TRUNCATE) on that one table, and adding the single event `operations.worker_status` to the `operations_read` category of the audit summary function. The table holds a worker name and a database-clock time only. The API and the workers share one database role, so a compromised API process could forge a heartbeat; this is accepted and stated in the spec. This authorizes no other write role or table, no alerting, and accepts no gate.

## Capacity observation — spec 096, approved 9 December 2026

The owner approved in chat, on Claude's recommendation after an independent review of the slice: the spec 096 view (PR #125), migration `0045_capacity_observations`, giving the runtime role INSERT, SELECT and UPDATE (no DELETE or TRUNCATE) on that one table although nothing in the application calls a writer yet, and adding the single event `operations.capacity_status` to the `operations_read` category of the audit summary function. The table holds a closed category, a byte count and a time that a database trigger sets itself, so the runtime role cannot record a backdated or future sample. The API and any future writer share one database role, so a compromised process could forge a byte count; this is accepted and stated in the spec. The view shows installation-wide values to any technical administrator (no per-member data). The 24-hour freshness and 5-second skew bounds are fixed engineering bounds, not a capacity threshold. The screen labels the two categories as recorded values only; what a future writer measures (for example the size of the Butler database, or the free bytes of the volume holding it) is for that writer's own spec and approval. This authorizes no probe, writer, role, alerting or history and accepts no gate.

## MVP scope, order and calendar coupling — owner decisions, 9 December 2026

Recorded from the owner's answers in chat. Planning and scope only; no gate is accepted, no connector or real account is authorized, and no code is approved beyond what an ordinary reviewed slice already allows.

- **Order.** Build the remaining synthetic-buildable MVP gaps first. Then run an autonomous, fully local browser sweep over every feature, in a disposable stack, with no model in the loop. Then connector spikes with real data, each approved separately. Production readiness (Docker, URL, TLS, backups, update and rollback on the production Mac) follows only once the MVP is fully implemented.
- **Calendar coupling.** For the MVP it means routine occurrences are shown beside calendar events, read-only (the spec 092 behaviour). Writing routine or task items to a real calendar comes in the version right after the MVP; conflict awareness between routines and events comes after that and is not optional. This sets the meaning of the Gate 5 item; it does not accept Gate 5.
- **Delegation expiry, offboarding and notification of the delegate (REV-02)** are not part of the MVP and are to be added explicitly in a future version.
- **Needs candidates (spec 090 follow-up).** Add overdue tasks and pending approvals as candidates, confirm, dismiss and snooze, calendar-derived needs, and suggested next actions, in two slices (the first two parts, then the others). Calendar-derived needs must say when freshness cannot be trusted.
- **Search.** Add literal search over calendar events, routines and approvals, then semantic search: documents (extracted text) and Memory first, other libraries only if an evaluation shows a gain, never finance, approvals or notifications. It needs a contract with numeric thresholds, a local embedding model with no egress, and filtering by permission before ranking. A database vector extension (pgvector) is acceptable in principle; its image, migration role and restore requirements are for that slice's own approval.
- **Approvals policy and portability.** Queue (items A14 and a reduced A9 of the owner's 9 December 2026 gap list) a deny-by-default approval and permission policy matrix (per person, connector and action class, with approval required for anything external, tested with a synthetic connector stub), and export of original document bytes with checksums and of full history. Coordinator and specialist routing (CORE-07), generalized discovery preferences (DISC-01), parent-managed and domain profiles and automatic memory move to after the MVP.

## Yearly routines and holiday dates — spec 097, approved 10 December 2026

The owner approved in chat, on Claude's recommendation and conditional on a clean independent review (given at commit `04f450c`): migration `0046_routine_holidays`, giving the runtime role SELECT, INSERT and DELETE (no UPDATE, no TRUNCATE) on the one table `routine_holidays`, a 64-row-per-scope cap trigger, and the new `holiday` receipt outcome. The table holds a scope, a date and the creating member only. The API and workers share one database role, so a compromised process could add or delete holiday dates directly, without the application's audit event, and so make routine tasks and reminders be skipped or not skipped; this is accepted and stated in the spec. Receipts are sealed, so once a `holiday` receipt exists the downgrade of this migration is refused by the database. This authorizes no holiday import, no shifting of dates, no ordinal rules and no other table or role, and accepts no gate.

## Node toolchain on one major — 10 December 2026

On Claude's question about Dependabot's `@types/node` major update (PR #108), the owner chose to move the toolchain to Node 26 instead of ignoring major `@types/node` updates. CI, the frontend image, `.nvmrc`, `engines`, the readiness pins and `@types/node` now name one major. This changes no runtime behaviour and authorizes nothing else; a later Node major is one change that moves all of those places together.

## Needs-candidate controls — spec 099, approved 10 December 2026

The owner approved in chat, on Claude's recommendation after an independent review of the slice at commit `4083a4f` (confirmed, no blocking finding): migration `0047_needs_candidate_states`, giving the runtime role SELECT, INSERT and UPDATE (no DELETE, no TRUNCATE) on the one table `needs_candidate_states`, which holds identifiers and a choice only. The API and workers share one database role, so a compromised process could change a viewer's choices directly, without the application's audit event; this is accepted. The owner also accepted the defaults of clarifications 2 to 5 of the specification: `approval_pending` is visible to every holder of the scope grant, a snooze ends at most 90 days ahead, the three audit event names as specified, and migration number 0047. Downgrading the migration drops the table and forgets every choice. This authorizes no other table or role, no calendar-derived needs and no suggested next actions (slice 2), and accepts no gate.

## Calendar-derived needs — spec 100, scoped approval, 11 December 2026

The owner agreed to this smaller scope of spec 100. The calendar rule keeps its threshold (more than 6 events from one calendar on one day), a candidate from data whose freshness cannot be trusted stays visible and says so, and suggested next actions stay read-only. The calendar candidate offers Confirm and a time-limited Snooze (at most 90 days), each applying to the whole calendar on every day. Permanent Dismiss is withheld for this rule until an undo exists: the views do not offer it, the server refuses it, and a dismissal already stored for the rule hides nothing. Other rules are unchanged. The owner approved migration `0048_needs_calendar_rule` for this scope. Its downgrade deletes every stored choice for the new rule, so confirmations and snoozes of busy-calendar candidates are lost and cannot be recovered by upgrading again. The migration does not itself forbid a dismissed row for this rule; the restriction is in the application. This authorizes no per-day choice, restore screen, other table, role or grant, no live provider and no merge, and accepts no gate.

## Connector permission policy — spec 102, PR #138, owner decision, 11 December 2026

The owner approved migration `0049_connector_policy` and the limited grant to `butler_runtime` (SELECT, INSERT and UPDATE only, no DELETE or TRUNCATE), for synthetic use. The new `connector_policies` table starts empty; downgrading drops the table and removes its policy rows. For the revised candidate, only an administrator may grant external-send permission. Each send requires one-time approval by its actual sender for the exact effect; other household members may neither authorize nor veto it. Scoped authorization, deny-by-default behavior and audit-before-release stay. No real connector, production deployment or release acceptance is approved, and the revised exact head is to be re-reviewed before merge. The audit event names and the working clarifications of the specification remain open. The master and register are updated in the A6 step.

## Creative Studio post-MVP planning — 12 December 2026

The owner authorized publishing the sanitized [Creative Studio plan](docs/CREATIVE_STUDIO.md) in Local Assistant Core. Adaptive color grading is the first planned capability. The internal milestone sequence starts with an editable synthetic round trip. Implementation scope and placement in a release require a separate decision after Everyday MVP acceptance. This publication authorizes planning only and grants no access to real media, deployment, model training or external delivery. No gate is accepted by this decision.

## Synthetic certificate and model availability observations — spec 109, approved 14 December 2026

The owner approved spec 109 in chat on 14 December 2026. The bounded scope authorizes migration `0050` for two tables that retain the latest synthetic certificate-validity and model-availability observations. The `butler_runtime` grant is limited to SELECT, INSERT and UPDATE on those two tables. DELETE, TRUNCATE, PUBLIC access grants and new roles are excluded. Both observation families use closed key catalogues and database timestamps. The technical administrator reads are counted by the existing audit summary.

The approval covers synthetic fixtures and authorized local engineering. Real certificate probes, model startup or provider calls, and external delivery remain outside the scope. Disposable PostgreSQL migration, downgrade, grant and denial evidence and independent review are required before merge. Gate 10 and host acceptance remain open.


## Synthetic asset and version catalogue — spec 110, approved 14 December 2026

The owner approved spec 110 migration `0051` in chat on 14 December 2026. For the bounded Gate 10 (RND-01) catalogue, migration `0051` follows `0050_cert_model_observations` and separates synthetic asset observations from owner-approved targets. The `butler_runtime` role may SELECT, INSERT and UPDATE observations and may only SELECT approved targets. Both tables use a stable, unique asset identity. The runtime cannot change an approved target or make one disappear by writing a duplicate observation. Observation statuses use a closed vocabulary and confer no approval. The approved-target relation is maintained by separately authorized administrative custody. No runtime application write route for target approvals is in scope.

The implementation must define the catalogue bounds, read-only presentation and audit mapping in the specification. Before merge, disposable PostgreSQL must prove upgrade and downgrade, exact role privileges, absence of PUBLIC grants, denial of DELETE and TRUNCATE, denial of every runtime write to approved targets, and correct association of targets with observations. Independent review is required. The scope is synthetic, with no live probes, model startup, outbound requests, external delivery or automated upgrades. Gate 10 verification and owner acceptance remain pending.


## Undo of daily-briefing choices — spec 111

The owner approved the undo migration and the `needs.undone` audit event on 16 December 2026. The slice brief (`scope.md` from the slice planner, released by standing delegation) describes the intended scope: that a viewer can find and explicitly undo their own active snooze or supported dismissal, which produces an audited neutral choice. The per-viewer and per-scope authority and the runtime role's SELECT, INSERT and UPDATE access stay as they are. No new grant, role or DELETE is added, and the calendar rule keeps no permanent dismissal. A repeated undo leaves one durable reversal and one audit event, and a failed audit write rolls the change back. Expired snoozes and confirmations keep their behaviour. The brief asks for a reviewed downgrade behaviour for neutral rows, and for audit history to be retained; those are the brief's wording, not an owner statement. Migration `0052` follows `0051_asset_version_catalogue`. The scope is synthetic; owner gate acceptance and real connector authority remain separate.

On 17 December 2026, the owner approved both migration behaviours tested at `4c8d96c` in [PR #154](https://github.com/LYF-FC/local-assistant-core/pull/154): the constraint permits a neutral row with both choice and snooze time NULL, and downgrade refuses while any such row exists. The refusal preserves choices and audit history. Other open questions in the spec are unchanged. The 409 refusal of an undo with nothing to undo is audited as a denial under the existing `needs.not_found` event, so the only new event type is the named `needs.undone`. Disposable PostgreSQL evidence and independent review are required before merge.

## Binary PDF upload and local filing limits — Spec 112, approved 18 December 2026

The owner approved migration `0053_pdf_upload_limits`, the 8 MiB limit per PDF and the 64 MiB retained quota per owner for [PR #155](https://github.com/LYF-FC/local-assistant-core/pull/155) on the reviewed candidate `9ad22af`, subject to fresh green CI before merge. Migration 0053 raises the document and local-folder filing size constraints to 8 MiB. Its downgrade refuses without modifying data while any original or filing exceeds 128 KiB. A sealed filing above that size prevents the in-place downgrade.

The candidate retains the existing 12-page digital PDF and two-page OCR bounds. This decision covers the migration and limits. It does not record family alpha acceptance, production deployment, broader document support or a model decision.

## Local Qwen4 invoice trial limits — Spec 113, approved 18 December 2026

The owner approved the 45-second invoice drafting deadline and 30-minute model keep-alive for the opt-in family-alpha invoice trial in [PR #156](https://github.com/LYF-FC/local-assistant-core/pull/156). The trial uses explicit thinking-off and the local, digest-pinned Qwen4 model. The default configuration remains disabled and retains its previous behavior when the optional settings are unset. For invoice review, prefer grounded and complete suggestions within the bound, with manual review available on an unavailable, incomplete or timed-out result.

The approval is limited to the family-alpha invoice trial. It does not activate the profile on a real stack or approve broader model deployment, cited-answer wiring, model selection, or family-alpha acceptance.

## Family alpha filing consent migration — Spec 114, migration 0054 approved

The owner explicitly approved migration `0054_filing_alpha_consent` for the Spec 114 branch (18 December 2026). It adds the nullable `folder_consent` column to `filing_executions`, the CHECK `ck_filing_consent` and a replacement of the `butler_filing_folder_binding` trigger function, and its downgrade refuses, changing nothing, while any consent value is set. No new grant is made; the runtime role's existing table-level privileges apply.

This decision covers the migration only. It does not activate `family_alpha` (the default stays `pilot`), accept the browser wording, lift the folder destination's development/test guard, authorize any rollout or real destination, or record owner acceptance of the feature. Disposable PostgreSQL evidence and independent review are still required before merge.

## Family alpha original filing migration — Spec 119, migration 0055 approved

The owner approved migration `0055_filing_opaque_original` for the Spec 119 branch, after reviewing the committed design (`4ba59dd`), in the A1 thread; the owner then directed A1 to make the feature work. The date of that approval is not recorded in the Spec 119 documents and is not stated here. The approval is quoted in [Spec 119](specs/119-opaque-original-filing/spec.md) ("Source of this contract") from the implementation brief `t_7e142568`. The migration replaces the function `butler_seal_filing()` with the `0039` body plus one rule that admits the derived original path of a copy-restricted PDF, so that a request for the unchanged original needs no invented invoice review. It adds no table, column, role or grant, and its downgrade refuses, changing nothing, while any such request exists.

This decision covers the migration only. It does not apply the migration to any non-disposable database, decide a release, activate `family_alpha`, approve the wording of the browser consent, the derived file name or the cap of three requests per document revision, or record owner acceptance of the feature. Those questions are open in the specification. Disposable PostgreSQL evidence, a recorded browser run and independent review are still required before merge.

## Spec 120 background OCR candidate — 22 December 2026

The owner approved a dedicated restart-safe OCR jobs migration and a 12-page trial on an isolated synthetic Mini installation. The existing two-page synchronous and family OCR limits, authorization boundaries and restricted-PDF refusal behavior remain in force. This decision covers candidate engineering and synthetic validation. Family activation, final resource settings and release acceptance remain open.

The candidate uses `0056_background_ocr_jobs` on top of `0055_filing_opaque_original`. It grants the runtime role SELECT and INSERT on OCR jobs and UPDATE on the declared state, result and lease columns. Identity columns are immutable and the table grants exclude DELETE and TRUNCATE. Background provenance has a distinct mode marker so legacy OCR receipts remain subject to the two-page ceiling. Independent review will verify that the concrete permission and native-worker changes stay within the approved boundary. See [Spec 120](specs/120-background-ocr-candidate/spec.md).

The owner also explicitly approved the provenance validator replacement in migration 0056 before PR #167 merged. Only a receipt marked as background OCR may record up to 12 pages. Unmarked OCR remains capped at two pages. This decision covers source integration and leaves the family installation and final resource settings outside its scope.

## Spec 121 typed childcare journal candidate — 22 December 2026

The owner approved synthetic engineering and validation of the typed journal with its dedicated schema and parent-only access rules. The isolated candidate uses migration `0057_care_journal` after `0056_background_ocr_jobs` and requires both the existing parent scope and active journal membership. Runtime grants are limited to the five journal tables, with membership read-only and revisions and receipts append-only. A scope revocation race remains open for review. Any extra privilege, family provisioning or deployment requires a separate decision.

## Spec 121 migration 0057 approved for merge — 25 December 2026

The owner approved migration `0057_care_journal` in their own words, "Yes, I approve migration 0057", for the head reviewed at `d729bb4`, for merging into main with PR #168. The migration text on main (`e5e3113`, after the merge) is identical to `d729bb4`: `git diff d729bb4 e5e3113` on `backend/alembic/versions/0057_care_journal.py` is empty. The approval therefore covers the merged text, which includes the journal grants described in [Spec 121](specs/121-childcare-journal-foundation/spec.md).

Not covered: switching the journal on for the family, real family data, migration `r122` of PR #169, and any later change to migration 0057 or its grants, each of which needs its own decision. This entry does not apply the migration anywhere and accepts no gate. It supplements the entry of 22 December 2026 above, which is not rewritten.

## Medicine duplicate question for both parents — 28 December 2026

The owner decided: "It should ask same dose or a new one over 4 hours for both parents." The 4-hour comparison of 24 December 2026 (C9), until now for the same parent only, applies to both parents for the same medicine. It is only a question: it does not block, merge by itself, schedule doses or advise. Implemented by [Spec 130](specs/130-medicine-both-parents/spec.md). This is not a merge approval and activates nothing on the family installation.

## Childcare food follow-ups and medicine reminders — 29 December 2026

The owner approved two childcare designs with their tables and runtime rights (`SELECT`, `INSERT`): one table for food decisions ([Spec 134](specs/134-childcare-food-history/spec.md), slice B) and two tables for medicine plans and cleared reminders ([Spec 140](specs/140-childcare-medicine-reminders/spec.md)). Planned vaccines are listed two weeks before their date. This approves building them. It is not a merge approval, a family activation or an acceptance.
