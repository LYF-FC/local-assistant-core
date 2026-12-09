# Spec 093 convergence

Branch engineering on `work/spec093/muse-publish-draft`. Not merged, not verified on a host, not accepted.

## Acceptance mapping

1. Owner delegates, delegate sees and closes; history and audit name the people: `test_assignee_closes_delegated_task`, `test_runtime_delegation_completion_and_visibility`, `test_assignee_may_cancel_and_history_names_them`.
2. Refusals leave no change: `test_ineligible_recipient_is_refused`, `test_private_task_cannot_be_delegated_or_seen`, `test_only_open_tasks_are_delegated`, `test_actor_without_the_scope_grant_cannot_delegate_or_close`, `test_body_scope_that_does_not_match_the_task_is_not_found`, `test_assignee_closing_needs_the_current_revision`.
3. Restricted PostgreSQL role, history seal, 0042 round trip: `test_history_rejects_unassigned_non_owner_actor`, `test_history_rejects_the_assignee_for_anything_but_closing`, `test_database_refuses_a_foreign_assignee_on_a_private_task`, `test_delegation_locks_the_recipient_before_the_task_row`, `test_0042_downgrade_clears_delegation_and_reupgrades`.

## Results

Hosted CI for the head named in the pull request description is the evidence for the backend, frontend, containers and PostgreSQL jobs. Local runs on a disposable PostgreSQL 17 are synthetic development checks. The local Mac backend run on Python 3.14 shows baseline failures unrelated to this slice and is not pass evidence.

Sensitivity: mutating the history seal to accept the assignee for any operation, removing the shared-scope assignee check, and locking the recipient after the task each fail a named test.

## Known gaps and notes

- No delegation screen and no delegate-side control in this slice; delegation and the delegate's closure are API-only here. Spec 094 adds the screens and routine-level delegation.
- No routine-level delegation, no notification to the delegate, no expiry or offboarding lifecycle (REV-02).
- The leakage sweep delegates to the owner (self-unassign), so it proves denial to non-owners but does not assign to another member; the delegation tests do.
- For a forgotten task the history parser cannot check the assignee (the snapshot is gone), so it accepts any actor for a completion or cancellation row.
- Downgrade leaves delegate-authored history rows that an older client rejects (see `docs/MANUAL_TASKS_AGENDA.md`).
- No agent claim of convergence or acceptance; the owner decides Gate 5.
