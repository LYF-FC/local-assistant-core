# Spec 136: code-only handoff of the childcare note importer

Slice brief: kanban task t_58011bb2 (A3, "prepare the existing Spec 136 importer for code-only handoff"). The brief comes from the slice planner and was released by standing delegation. It is not an owner decision. The importer itself is specified in [Spec 121, note import](../121-childcare-journal-foundation/spec.md); this folder describes only the reconciliation work.

## What this slice is

The importer (commit `28a35b7`, branch `work/gamma-private-import/a3-repeatable-note-import`) was built on main `ba3f598`. Main has moved on: the slice brief pins `8f0cc43` (PR #192), reached after a first merge of `ffed623` (PR #181) was found to be the wrong base. This slice produces a clean local review candidate: the pinned main `8f0cc43` merged into the importer, conflicts resolved, the existing `.docx` flow unchanged, and a written account of what the importer touches that A1 must decide on. It adds no feature.

## Reconciliation pass (t_a99a61b5)

Slice brief t_a99a61b5 pins `3c00c98e17408a6c65a85a2841f3f061595a1795` (PR #193, the childcare vaccine record, Spec 138; it has `8f0cc43` as first parent). It is merged `--no-ff` into `6abe135`. A1 reported conflicts in `CarePanel.tsx` and `scripts/care-browser-fixtures.py`; both are resolved (see "Overlap"). The one whitespace warning in `CareImport.tsx` (blank line at end of file) is removed. Nothing else in the importer is edited. The requirements below (R1 to R6) apply unchanged to this pass.

## Hardening pass (t_73e25c22): DOCX XML parser

Slice brief t_73e25c22 (from the slice planner, released by standing delegation; not an owner decision) on head `14e8f5c`. `bandit -r app ../pdf-worker -q` reported B405 (import of `xml.etree`) and B314 (`ElementTree.fromstring` on user-provided XML) in `app/care_docx.py`.

- H1. `care_docx.py` parses `word/document.xml` with `defusedxml.ElementTree.fromstring` (DTD, entities and external references forbidden). The byte check for `<!DOCTYPE`/`<!ENTITY` stays as the first layer; the parser is a second layer that also catches declarations hidden in another encoding (for example UTF-16), which the byte check cannot see.
- H2. A defusedxml refusal maps to `unsafe_document`; malformed XML stays `not_docx`. `MAX_FILE_BYTES`, `MAX_XML_BYTES`, `MAX_MEMBERS`, `MAX_PARAGRAPHS`, the encrypted-member check and all error codes are unchanged; accepted documents give the same paragraphs.
- H3. Dependency: `defusedxml>=0.7.1,<1` is added to `[project] dependencies` in `backend/pyproject.toml`, and two matching lines to `backend/uv.lock` (edited by hand because `uv lock` needed an approval that was not available; `uv run --locked` then accepted the lock). The package, version and hashes were already in the lock. This is a dependency declaration for A1 to review; it involves no migration or grant.
- H4. Not changed: JSON adapter, migrations, grants, routes, frontend, product behaviour.
- Open: the container image build was not run, so that it installs the new runtime entry is unverified.

## Pinned identities

| Item | Value |
|---|---|
| Importer commit (second-parent line) | `28a35b73a6d36ddb766cfee5096a520804666298` (parents `1ae6388` importer branch, `ba3f598` main) |
| Importer-only diff | `git diff ba3f598 28a35b7`: 30 files, +3117 / -49 |
| Target base (slice brief t_dd652d94) | `8f0cc43eab2e371ae98a5d9de4efccc623eaece9` (PR #192) |
| Target base (slice brief t_a99a61b5) | `3c00c98e17408a6c65a85a2841f3f061595a1795` (PR #193, vaccine record) |
| Earlier, wrong base | `ffed623` (PR #181), merged in `3828fd8`; it is an ancestor of the pinned base but not the base itself |

## Requirements

- R1. Current main is merged into the importer without dropping behaviour from either side: the importer routes, the main parent-only export route, the OIDC migration `0058` and the login limits.
- R2. The existing `.docx` flow (`care_docx.py`, `care_note.py`, `care_import.py`, `CareImport.tsx`, the two routes) is unchanged by the reconciliation. Conflict resolution may only combine lines, plus the one export line named in the findings.
- R3. No migration, grant, table or column is added. The importer needs none. Exception, hardening pass (t_73e25c22): `defusedxml` (already locked at 0.7.1 as a dev-only transitive dependency) is declared as a runtime dependency; no new package or version enters the lock.
- R4. The leakage inventory credits for the import and export routes, and both browser phases stay switched on in `scripts/test-containers.sh`.
- R5. The JSON adapter is not added here. It belongs to Claude chat after A1 makes an audited synthetic base available.
- R6. Only synthetic data is used. No private note or artifact was read.

## Clarifications

- C1. "Second parent" is read as `ba3f598` (main at the time of the merge): the importer-only diff is `ba3f598..28a35b7`.
- C2. The brief names the receipts of A4 `t_1d9b8a2b` and A5 `t_089920ad`. Their workspaces were not found in `~/.hermes/kanban/workspaces`, so this slice could not reuse them and re-did no review or PostgreSQL work. What the repository itself records about A4/A5 (Spec 121 convergence, "Focused exact-head validation needed") is quoted instead.
- C3. The base in the first brief (`8f0cc43`) was not an ancestor of the worktree head; the first slice merged `ffed623` instead. The follow-up brief (t_dd652d94) corrects this: `8f0cc43` is merged into `3828fd8` in the same worktree. A1 reported conflicts in `care_journal.py`, `CarePanel.tsx`, `care-api.test.ts` and `styles.css`; they are resolved as described under "Overlap".
- C4. Main's change `8f0cc43` brought food history (Spec 134), the day summary (Spec 135), medicine for both parents (Spec 130) and others. In the medicine duplicate window main now looks at either parent's exact entry within 4 hours; the importer's `any_actor` flag only widens the first (30 minutes / same date) window, as before.

## Findings for A1

### Migration and grants

- The importer adds no revision. Alembic head on main is `0058_oidc_pairing` (after the owner-approved `0057_care_journal`). The importer's tables are the five reviewed ones; its runtime grants are those already in `runtime_role.py` (SELECT/INSERT on entries, revisions and receipts; UPDATE only on `care_entries.current_revision`).
- The storage proposal [import-storage-proposal.md](../121-childcare-journal-foundation/import-storage-proposal.md) says its migration would follow `0057`. That is now stale: a revision would have to follow `0058`. It remains a proposal. **It awaits owner approval** (migration, new table, one SELECT/INSERT grant, CHECK change), then independent review.

### Recovery

- Imported entries are ordinary rows of the five care tables, so a database restore carries them. This slice ran no restore rehearsal for imported rows (Spec 121 convergence: "Restore rehearsal for imported entries" not run).
- No copy of the uploaded file is kept, so there is nothing else to restore and nothing to recover the original from.
- Main's parent-only export (`care_journal.export_journal`) has a test that the export equals what a parent can read in the history. The importer adds public provenance (kind, paragraph, reading; never the line key) to the history revision, so the merged tree failed that test until the same field was added to the export revision. This slice adds that one line (`care_journal.py`). It adds a key to export format version 1; whether that needs a version change, and whether the field should be there at all, is open (Q19). No test creates an imported entry and then exports it; that case is untested.

### Erase

- Revisions and receipts are append-only for the runtime role (no UPDATE or DELETE; the database refuses). An imported entry therefore cannot be erased or forgotten by the application; a void keeps the withdrawn values. Spec 121 Q5 (retention, export, forgetting) is unanswered. Importing real notes before Q5 is decided would make the data impossible to remove through the application.

### Overlap with current childcare changes on main

Textual conflicts in the first merge (`ffed623`; six files, resolved by keeping both sides): `care_routes.py` (import routes and the export route), `mvp_leakage_inventory.py` (route credits), `CarePanel.tsx` and `care-api.test.ts` (import lists), `scripts/care-browser-fixtures.py` (audit marker list and the two audit assertions), and the Spec 121 `convergence.md` (two sections). Files edited by both sides and merged without conflict: `care_journal.py`, `care-api.ts`, `styles.css`, `scripts/test-containers.sh`. Semantic clash found by a test, not by a textual conflict: the export (see Recovery). Only one added line outside conflict resolution.

Second merge (`8f0cc43`), four textual conflicts: `care_journal.py` (the duplicate-question docstring, and the medicine window: main's `given` list is kept, the importer's own-entries list `mine` and the `seen` set are gone, `any_actor` still applies to the first window); `CarePanel.tsx` (both import lists: `CareImport` and `CareDaySummary`, `loadFoods`, `needsName`, `Food`, `Foods`); `care-api.test.ts` (both import lists); `styles.css` (`.care-import` and `.care-summary` rules). Behaviour change to check: a medicine entry within 4 hours is now matched against the importing parent's own entries only through main's rule (either parent), not through a separate importer list. Whether a repeated medicine from the same parent still yields the same question as before the merge was checked only by the existing tests (see convergence.md).

Third merge (`3c00c98`), two textual conflicts. `CarePanel.tsx`, the entry-history line: main's version passes `full = true` to `describeValues` (so vaccine details show in full); the importer's version appends " · imported from note, line N". The merged line has both. `scripts/care-browser-fixtures.py`, the audit-leak marker list: main added "Dr Synthetic" and "SYN-001", the importer added "carrot", "08:30 bottle" and "line_key"; the merged list has all of them. Files merged without conflict that both sides touched: `care_journal.py`, `care_routes.py`, `care_types.py`, `care-api.ts`, `mvp_leakage_inventory.py`. Vaccine entries are not produced by the importer, and no test imports a note and then records or reads a vaccine; that combination is untested. This pass adds no migration or grant (main's PR #193 added none either, per its own spec; not re-audited here).

## Open questions (none answered by the owner)

The owner has not answered any of these. Numbers follow Spec 121; note that Spec 121 uses Q9 twice (void rules, and source preservation).

- Q5 retention, export and forgetting; Q9 (void rules) and Q9 (source preservation and storage); Q10 latest entry after an import; Q11 duplicate window; Q12 real note shape; Q13 parent-only lines; Q14 caps and chunking; Q15 food history; Q16 request size; Q17 voided imported line; Q18 meaning of "accepted/rejected preview receipts".
- Q19 (new). Should the journal export include the import provenance of an entry?
- Q20 (new). The JSON adapter: its input format and review are Claude chat's, after A1 provides the audited synthetic base.

## Data leaving the private environment

None. Nothing is sent anywhere; no AI call; synthetic fixtures only.

## Not in this slice

The JSON adapter (see slice B below), any migration or grant, real data, an import run, a push, hosted CI, deployment, status records (updated in the A6 step).

# Slice B: a reviewed note

**Status:** branch engineering, synthetic evidence only. **Author:** Claude chat, after the audited base `b3d647a`.

A parent reviewed the historical note line by line outside Butler. The result is a JSON file of typed entries. This slice lets the same "Import a note" screen read that file. The `.docx` flow is unchanged.

- B1. The phone accepts a `.json` file of format `butler-childcare-import`, version 2, in the journal's own time zone. It refuses a file with an entry that still needs a review, without a time or date, or with a repeated reference.
- B2. The phone sends the entries in batches of at most 200. The original lines, the lines left out and the review remarks in the file are never sent. The file is not kept.
- B3. The server checks each entry by the same rules as a typed one and saves it through the same step: parent access, journal lock, receipt, audit without contents. Only appointments and planned vaccines may lie ahead.
- B4. The emoji beside a date (spec 139) becomes that day's journal entry. Vaccines keep their details (spec 138).
- B5. An entry is known by its note (the digest of the original document) and its reference in it. Another note that reuses a reference is checked like a new one. Once saved it is never written again, also after a correction or a cancellation. If a later file says something else, the journal keeps what it has and the screen counts the difference.
- B6. An entry close to one that was not in the file is a question: leave it out (the default) or import it as a different event. Nothing is merged. Entries of the same note are never questioned against each other, also after an interruption: a parent already told them apart. Entries of another note always are.
- B7. Each batch is saved whole or not at all. After a stop or a lost connection the same file carries on where it stopped.
- B8. The entry's history shows "imported from note, line N". The provenance keeps the reference and a digest, which no one sees in the application.
- B9. An imported entry about the past is history: it does not enter typical nights (spec 141), a dose answers no reminder, and
  a planned vaccine whose date had passed when it was imported is not listed. An imported vaccine that is still to come is
  listed two weeks before, like a typed one (owner's decision, 30 December 2026; spec 140, R16). A past plan becomes a plan again only when a parent
  moves its date to that day or later. Another past date, an edited note, or taking "given" back does not. Days are those of the journal's
  time zone.
- B10. No migration, grant, role, model or outbound access. The four import routes share the existing 1 MiB request bound.

**Limits a parent must know:** an import can only be undone entry by entry, and nothing can be erased (Q5 above is still open). Before a real import: the sign-in check, one restored backup and a fresh backup.

**Answered for this slice:** Q12, Q14 and Q20. Q19 is unchanged: the export shows the line, not the reference.
