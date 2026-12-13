# Creative Studio

Creative Studio is a post-MVP plan for local, professional media post-production. Its first proposed capability is adaptive color grading. A reviewer would receive an editable grade, adjust or disable it, and approve an exact revision for rendering while the original media stays intact.

## Proposed workflow

1. Select the project and confirm the source media. Verify transfer completion, file hashes and dependencies before opening a job. Detect duplicate submissions and quarantine conflicts.
2. Prepare a reversible grade with separate controls for technical **Balance**, creative **Look** and human **Fine Tuning**. Keep the original media immutable and record source, transform and profile versions. Preserve deliberate lighting changes and support leaving a clip unchanged.
3. Return a versioned editable project and a quality report. Prefer native controls and document any replaceable LUT fallback. A rendered preview supports comparison alongside the editable project. DaVinci Resolve Free is the proposed review target. Supported versions, formats and effects must be demonstrated in the pilot.
4. Require explicit human approval for the exact revision and current authorization before rendering. Revision changes and revoked grants invalidate approval. Use idempotent jobs and preserve prior revisions when edits conflict. Recovery must check current authority before resuming. External delivery requires separate approval.

Project media, profiles and feedback stay within their authorized scopes. Explicit creative direction takes precedence over inherited preferences. Keep inference local. Learning from source and approved revisions requires separate rights and purpose authorization, with provenance, withdrawal and retention rules, project-level evaluation splits, explicit promotion and tested rollback. Grading leaves the underlying footage intact and excludes generative changes to frames.

## Proposed milestones

| Milestone | Evidence before progressing |
| --- | --- |
| Editable round trip | Verify a completed synthetic transfer, open and edit the grade on the review workstation, relink dependencies, and render the exact approved revision. Demonstrate agreed parity, intact originals and interruption recovery. |
| Authorized dataset | Reproduce eligible original and approved pairs with reliable shot and frame alignment, documented rights and a held-out split by entire project. |
| Technical Balance | Evaluate conservative corrections on unseen footage, including unchanged and intentionally low-light controls. Report uncertainty and technical quality. |
| Creative Look | Evaluate a separately editable personalized look. Record Balance and Look provenance and measure human correction effort. |
| Scoped profiles and learning | Evaluate inherited project preferences, isolation across clients, versioned feedback, promotion and rollback. |
| Complex sequences | Test shot matching, temporal stability, selective edits and preservation of skin, texture and intentional shadows on supported review targets. |
| End-to-end workflow | Demonstrate a full approved project from ingestion through exact-revision render, archive and recovery, with separate artistic and operational approval. |

These milestones are ordered within Creative Studio. Placement in a Local Assistant Core release remains open. Any evaluation of a shared project server follows a successful editable round trip and a separate scope decision.

## First pilot and review

After Everyday MVP acceptance, propose one synthetic local round trip for separate authorization. Before work starts, agree on the worker and review versions, editable formats, project permissions, storage and recovery boundaries, color tolerances and resource limits. Exercise partial and duplicate transfers, mismatched hashes, missing dependencies, concurrent edits, cross-project access, stale approvals and revocation after restore. Record the exact tested artifacts and revisions, the operator walkthrough, measured results and honest failure states.

This planning scope grants no authority to implement, deploy, access real project media, train a model or deliver output externally.
