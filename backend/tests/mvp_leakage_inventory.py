"""Route inventory for the whole-MVP leakage suite (Gate 1): every registered operation, exactly one
classification. Executable and kept next to the tests; it is not a status register.

* ``swept``: exercised by ``mvp_leakage_support`` through the named adapter operation, in
  ``test_mvp_leakage.py::test_sweep[<adapter>]`` (SQLite) and
  ``integration/test_mvp_leakage_postgres.py::test_sweep[<adapter>]`` (restricted role).
  ``test_mvp_leakage.py::test_every_swept_route_was_requested`` checks, from the requests really made,
  that a swept route was called.
* ``credited``: covered by existing tests named exactly (file and function); the note says what they
  establish and where they are weaker than this suite.
* ``excluded``: not covered here, with the reason. Reasons that begin ``uncovered limitation`` name a
  gap this batch did not close.

The Work module is excluded as a whole: it has its own authority suites (listed below).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    kind: str
    adapter: str = ""
    what: str = ""
    tests: tuple = ()
    reason: str = ""


def swept(adapter, what):
    return Entry("swept", adapter=adapter, what=what)


def credited(reason, *tests):
    return Entry("credited", tests=tests, reason=reason)


def excluded(reason):
    return Entry("excluded", reason=reason)


AUTH_PREFIX = "/api/v1/auth/"  # authentication routes: out of this suite's scope by definition

WORK_SUITES = (
    "test_work_access.py",
    "test_work_authority.py",
    "test_work_lifecycle.py",
    "integration/test_work_authority_postgres.py",
    "integration/test_work_read_postgres.py",
    "integration/test_work_drafts_postgres.py",
    "integration/test_work_interface_postgres.py",
)
WORK_REASON = (
    "the Work module has its own authority suites ("
    + ", ".join(WORK_SUITES)
    + "), its own roles and brokered reads; it is outside this sweep's household actor model"
)

DOCS_ISO = "test_documents_isolation.py"
DOCS_ISO_PG = "integration/test_documents_isolation_postgres.py"


def docs_tests(*names):
    return tuple(f"{DOCS_ISO}::{n}" for n in names) + tuple(f"{DOCS_ISO_PG}::{n}" for n in names)


ENTRIES = {}


def add(method, path, entry):
    assert (method, path) not in ENTRIES, (method, path)
    ENTRIES[(method, path)] = entry


def group(prefix, rows):
    for method, tail, entry in rows:
        add(method, prefix + tail, entry)


group(
    "/api/v1/approvals",
    [
        ("POST", "", swept("approvals", "create")),
        ("POST", "/query", swept("approvals", "listing")),
        ("GET", "/{identifier}", swept("approvals", "read")),
        ("POST", "/{identifier}/cancel", swept("approvals", "mutation:cancel")),
        ("POST", "/{identifier}/consume", swept("approvals", "mutation:consume")),
        ("POST", "/{identifier}/decide", swept("approvals", "mutation:decide")),
    ],
)
group(
    "/api/v1/calendars",
    [
        ("POST", "", swept("calendars", "create")),
        ("POST", "/briefing", swept("calendars", "view:briefing")),
        ("POST", "/query", swept("calendars", "listing")),
        ("POST", "/{identifier}/export", swept("calendars", "export_one")),
        ("POST", "/{identifier}/forget", swept("calendars", "mutation:forget")),
        ("POST", "/{identifier}/history", swept("calendars", "history")),
        ("POST", "/{identifier}/import", swept("calendars", "mutation:import")),
        ("POST", "/{identifier}/read", swept("calendars", "read")),
        ("POST", "/{identifier}/unavailable", swept("calendars", "mutation:unavailable")),
        ("POST", "/{identifier}/provider", swept("calendar-provider", "mutation:provider")),
        ("POST", "/{identifier}/sync", swept("calendar-provider", "mutation:sync")),
        ("POST", "/{identifier}/sync-status", swept("calendar-provider", "read")),
    ],
)
group(
    "/api/v1/needs",
    [
        (
            "POST",
            f"/{action}",
            credited(
                "own-viewer state only: another member's private record answers 404, a revoked grant and a "
                "bad CSRF token are refused, and one viewer's choice never changes another's briefing",
                "test_needs_candidate_controls.py::test_choices_are_private_to_their_viewer",
                "test_needs_candidate_controls.py::test_a_refused_action_writes_nothing",
            ),
        )
        for action in ("confirm", "dismiss", "snooze")
    ]
    + [
        (
            "POST",
            f"/{action}",
            credited(
                "own-viewer state only (spec 111): the list and the undo read and change only the "
                "caller's own rows, another viewer or a revoked grant gets nothing and changes nothing, "
                "and a missing session or bad CSRF token is refused",
                "test_needs_candidate_controls.py::test_one_viewer_cannot_see_or_undo_anothers_choice",
                "test_needs_candidate_controls.py::test_undo_refuses_bad_sessions_and_input",
            ),
        )
        for action in ("undo", "choices")
    ],
)
group(
    "/api/v1/policy",
    [
        (
            "POST",
            f"/{action}",
            credited(
                "own-person rows only: another member never sees or revokes them (only an administrator "
                "may grant or revoke external_send for a designated person), and a missing session "
                "or bad CSRF token is refused without changing a policy row; no household content is "
                "stored",
                "test_connector_policy.py::test_permissions_are_private_to_their_person",
                "test_connector_policy.py::test_every_route_refuses_a_missing_session_or_bad_csrf_token",
                "test_connector_policy.py::test_an_ordinary_user_cannot_grant_external_send_to_themselves_or_anyone",
                "test_connector_policy.py::test_an_ordinary_user_cannot_revoke_someone_elses_send_permission",
            ),
        )
        for action in ("query", "grant", "revoke")
    ],
)
group(
    "/api/v1/context",
    [
        ("GET", "/candidates", swept("context", "listing")),
        ("POST", "/preview", swept("context", "read")),
    ],
)
group(
    "/api/v1/discovery",
    [
        ("POST", "", swept("discovery", "create")),
        ("GET", "", swept("discovery", "listing")),
        ("GET", "/{identifier}", swept("discovery", "read")),
        ("PUT", "/{identifier}/details", swept("discovery", "mutation:details")),
        ("PUT", "/{identifier}/feedback", swept("discovery", "mutation:feedback")),
        ("POST", "/inbox", swept("discovery", "view:inbox")),
        (
            "POST",
            "/ideas",
            credited(
                "asserts 401/403 for no session, scope and CSRF, a foreign idea refused with 404 for a holder of "
                "the same private scope and for a revoked grant; seeds one idea only",
                "test_discovery_ideas.py::test_owner_scope_revocation_session_origin_and_csrf",
            ),
        ),
        (
            "POST",
            "/digest",
            credited(
                "asserts a holder of the same private scope gets 404 on preview and 409 on download, a revoked "
                "grant 403, no session 401; the other-scope and changed-record cases refuse the whole copy",
                "test_discovery_digest.py::test_owner_scope_session_origin_csrf_and_session_bound_review",
                "test_discovery_digest.py::test_feedback_change_forgetting_and_other_scope_record_refuse_whole_copy",
            ),
        ),
    ],
)
group(
    "/api/v1/document-answers",
    [
        (
            "POST",
            "",
            credited(
                "answers and citations exclude foreign private sources alone and mixed, on a live revoked grant "
                "and a replayed logged-out session, on SQLite and the restricted PostgreSQL role",
                *docs_tests(
                    "test_answers_exclude_foreign_private_sources_alone_and_mixed",
                    "test_grant_revocation_withholds_documents_and_answers_on_a_live_session",
                    "test_replaying_a_logged_out_session_credential_releases_nothing",
                ),
            ),
        ),
    ],
)
group(
    "/api/v1/documents",
    [
        ("POST", "", swept("documents", "create")),
        ("POST", "/query", swept("documents", "listing")),
        ("POST", "/export", swept("documents", "export")),
        ("POST", "/{identifier}/read", swept("documents", "read")),
        ("POST", "/{identifier}/history", swept("documents", "history")),
        ("POST", "/{identifier}/original", swept("documents", "by_id:original")),
        ("POST", "/{identifier}/original/download", swept("documents", "by_id:original_download")),
        (
            "POST",
            "/upload",
            credited(
                "spec 112 binary create: session, CSRF, origin and scope grant are checked before the "
                "body is read (a revoked or foreign scope, a bad token and a foreign origin are "
                "refused with nothing stored), and the stored document is the caller's own",
                "test_binary_upload.py::test_authority_is_checked_before_the_body_is_read",
                "test_binary_upload.py::test_only_the_owner_reads_a_private_original",
            ),
        ),
        ("POST", "/{identifier}/excerpt", swept("documents", "by_id:excerpt")),
        ("POST", "/{identifier}/correct", swept("documents", "mutation:correct")),
        ("POST", "/{identifier}/replace", swept("documents", "mutation:replace")),
        ("POST", "/{identifier}/forget", swept("documents", "mutation:forget")),
        ("POST", "/{identifier}/archive", swept("document-storage", "mutation:archive")),
        ("POST", "/{identifier}/archive/status", swept("document-storage", "read")),
        ("POST", "/{identifier}/extract", swept("document-storage", "mutation:extract")),
        (
            "POST",
            "/{identifier}/ocr-jobs",
            credited(
                "spec 120 background OCR (default off): another signed-in user and a foreign scope get 403 or "
                "404, and no job row is created in either case",
                "test_ocr_jobs.py::test_another_owner_or_scope_cannot_use_the_jobs",
            ),
        ),
        (
            "POST",
            "/{identifier}/ocr-jobs/status",
            credited(
                "spec 120 background OCR: the same refusals (another user, foreign scope) for the status read",
                "test_ocr_jobs.py::test_another_owner_or_scope_cannot_use_the_jobs",
            ),
        ),
        (
            "POST",
            "/{identifier}/ocr-jobs/retry",
            credited(
                "spec 120 background OCR: the same refusals (another user, foreign scope) for a retry",
                "test_ocr_jobs.py::test_another_owner_or_scope_cannot_use_the_jobs",
            ),
        ),
    ],
)
group(
    "/api/v1/email-intake",
    [
        ("POST", "", swept("email-intake", "create")),
        ("POST", "/{identifier}/read", swept("email-intake", "read")),
        ("POST", "/{identifier}/export", swept("email-intake", "export_one")),
    ],
)
group(
    "/api/v1/filing",
    [
        ("POST", "/request", swept("filing", "mutation:request")),
        (
            "POST",
            "/request-original",
            credited(
                "asserts another signed-in user gets 403 or 404, a foreign scope is refused, and no filing row "
                "or file is created in either case",
                "test_filing_original.py::test_another_owner_or_scope_cannot_use_the_consent",
            ),
        ),
        ("POST", "/cancel", swept("filing", "mutation:cancel")),
        ("POST", "/query", swept("filing", "listing")),
        ("POST", "/history", swept("filing", "read")),
    ],
)
group(
    "/api/v1/finance",
    [
        ("POST", "", swept("finance", "create")),
        ("POST", "/query", swept("finance", "listing")),
        ("POST", "/export", swept("finance", "export")),
        ("POST", "/{identifier}/read", swept("finance", "read")),
        ("POST", "/{identifier}/history", swept("finance", "history")),
        ("POST", "/{identifier}/export", swept("finance", "export_one")),
        ("POST", "/{identifier}/correct", swept("finance", "mutation:correct")),
        ("POST", "/{identifier}/accept", swept("finance", "mutation:accept")),
        ("POST", "/{identifier}/forget", swept("finance", "mutation:forget")),
    ],
)
add("GET", "/api/v1/health", excluded("unauthenticated liveness: no stored data, no identifier"))
add("GET", "/api/v1/live", excluded("unauthenticated liveness: no stored data, no identifier"))
add(
    "GET",
    "/api/v1/system/summary",
    excluded("returns no body; only requires the identity foundation"),
)
group(
    "/api/v1/installation",
    [
        (m, "/" + t, swept("installation", "admin"))
        for m, t in (
            ("POST", "apply"),
            ("POST", "export"),
            ("POST", "history"),
            ("POST", "preview"),
            ("POST", "read"),
        )
    ],
)
group(
    "/api/v1/childcare-model",
    [
        (
            "POST",
            path,
            credited(
                "names of the local models and the choice of one (spec 143): technical_admin only, no journal data",
                "test_care_model.py::test_only_an_administrator_sees_tries_or_chooses",
            ),
        )
        for path in ("/read", "/select", "/try")
    ],
)
group(
    "/api/v1/invoices",
    [
        ("POST", "/{identifier}/read", swept("invoices", "read")),
        ("POST", "/{identifier}/history", swept("invoices", "history")),
        ("POST", "/{identifier}/duplicates", swept("invoices", "by_id:duplicates")),
        ("POST", "/{identifier}/export", swept("invoices", "export_one")),
        ("POST", "/{identifier}/prepare", swept("invoices", "mutation:prepare")),
        ("POST", "/{identifier}/review", swept("invoices", "mutation:review")),
        ("POST", "/{identifier}/forget", swept("invoices", "mutation:forget")),
        (
            "POST",
            "/{identifier}/draft",
            credited(
                "asserts a shared reader and technical admin get 403, a holder of the same private scope gets 404 "
                "and a revoked grant is refused with 403, all without a model dispatch",
                "test_invoice_draft_api.py::test_only_the_current_owner_with_current_permission_can_draft",
            ),
        ),
        *[
            (
                "POST",
                f"/{{identifier}}/{op}",
                credited(
                    "asserts a holder of the same private scope gets 404 for plan, approve_plan and withdraw_plan "
                    "and that a revoked grant is refused with 403",
                    "test_invoice_filing.py::test_plan_private_admin_revocation_and_request_boundaries",
                ),
            )
            for op in ("plan", "approve_plan", "withdraw_plan")
        ],
    ],
)
group(
    "/api/v1/jobs",
    [
        ("POST", "", swept("jobs", "mutation:create")),
        (
            "GET",
            "/{identifier}",
            credited(
                "asserts another user gets 404 for the job id and for a random id",
                "test_jobs.py::test_scope_privacy_and_review_csrf",
            ),
        ),
        (
            "POST",
            "/{identifier}/review",
            credited(
                "asserts a 403 for the requester's own review; weaker than this suite (one actor)",
                "test_jobs.py::test_scope_privacy_and_review_csrf",
            ),
        ),
    ],
)
group(
    "/api/v1/memory",
    [
        ("POST", "", swept("memory", "create")),
        ("GET", "", swept("memory", "listing")),
        ("GET", "/export", swept("memory", "export")),
        ("POST", "/query", swept("memory-search", "listing")),
        ("GET", "/{identifier}", swept("memory", "read")),
        ("GET", "/{identifier}/history", swept("memory", "history")),
        ("PATCH", "/{identifier}", swept("memory", "mutation:correct")),
        ("POST", "/{identifier}/forget", swept("memory", "mutation:forget")),
    ],
)
group(
    "/api/v1/notifications",
    [
        ("POST", "/query", swept("notifications", "listing")),
        ("POST", "/history", swept("notifications", "read")),
    ],
)
group(
    "/api/v1/operations",
    [
        ("POST", "/read", swept("operations", "admin")),
        ("POST", "/audit-summary", swept("operations", "admin")),
        ("POST", "/work-status", swept("operations", "admin")),
        ("POST", "/recovery-status", swept("operations", "admin")),
        ("POST", "/worker-status", swept("operations", "admin")),
        ("POST", "/capacity-status", swept("operations", "admin")),
        ("POST", "/certificate-status", swept("operations", "admin")),
        ("POST", "/model-status", swept("operations", "admin")),
        ("POST", "/asset-version-status", swept("operations", "admin")),
    ],
)
group(
    "/api/v1/reminders",
    [
        ("POST", "/action", swept("reminders", "mutation:cancel")),
        ("POST", "/export", swept("reminders", "export")),
        ("POST", "/history", swept("reminders", "history")),
        ("POST", "/query", swept("reminders", "listing")),
        ("POST", "/read", swept("reminders", "read")),
        ("POST", "/schedule", swept("reminders", "mutation:schedule")),
        ("POST", "/preferences/read", swept("reminders", "preferences")),
        ("POST", "/preferences/save", swept("reminders", "preferences")),
    ],
)
group(
    "/api/v1/routines",
    [
        ("POST", "", swept("routines", "create")),
        ("POST", "/query", swept("routines", "listing")),
        ("POST", "/{identifier}/read", swept("routines", "read")),
        ("POST", "/{identifier}/history", swept("routines", "history")),
        ("POST", "/{identifier}/export", swept("routines", "export_one")),
        ("POST", "/{identifier}/occurrences", swept("routines", "by_id:occurrences")),
        ("POST", "/{identifier}/correct", swept("routines", "mutation:correct")),
        ("POST", "/{identifier}/delegate", swept("routines", "mutation:delegate")),
        ("POST", "/{identifier}/action", swept("routines", "mutation:pause")),
        *[
            (
                "POST",
                f"/holidays/{operation}",
                credited(
                    "scope-keyed date list holding no record content: asserts a user without the scope "
                    "grant gets 403 on query, add and remove and sees no date, a missing or forged "
                    "request token 403 and a cleared session 401/403, and that a private list never "
                    "appears in the shared one; SQLite only here",
                    "test_routine_yearly.py::test_holiday_lists_are_scoped_and_authorized",
                ),
            )
            for operation in ("query", "add", "remove")
        ],
        (
            "POST",
            "/preview",
            excluded(
                "stateless: computes a plan from the caller's own submitted values; reads no stored record"
            ),
        ),
    ],
)
group(
    "/api/v1/speech",
    [
        (
            "GET",
            "/status",
            excluded(
                "speech is disabled by default and holds no stored record; reports a configuration flag"
            ),
        ),
        (
            "POST",
            "/synthesize",
            excluded(
                "stateless text-to-speech of the caller's own submitted text; no stored record"
            ),
        ),
    ],
)
CARE_REASON = (
    "parent-only childcare journal (spec 121): the caller needs the parents_child scope and an active "
    "membership of the named journal, so household access and technical_admin see nothing; every "
    "refusal is the same 403, and an unknown entry in an accessible journal is a 404"
)
CARE_ACCESS = (
    "test_care_journal.py::test_only_active_members_with_the_parent_scope_can_use_a_journal"
)
group(
    "/api/v1/care",
    [
        (
            "POST",
            "/journals",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_journal.py::test_journals_lists_only_the_callers_active_journals",
            ),
        ),
        (
            "POST",
            "/timeline",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_journal.py::test_the_day_follows_the_journal_timezone_and_precisions_stay_explicit",
            ),
        ),
        *(
            (
                "POST",
                path,
                credited(
                    CARE_REASON,
                    CARE_ACCESS,
                    "test_care_answers.py::test_everyone_else_is_refused_alike",
                ),
            )
            for path in ("/ask", "/handover", "/doctor")
        ),
        (
            "POST",
            "/receipt",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_at_once.py::test_a_save_can_be_looked_up_by_its_key_and_only_by_who_made_it",
            ),
        ),
        *(
            (
                "POST",
                path,
                credited(
                    CARE_REASON,
                    CARE_ACCESS,
                    "test_care_captures.py::test_everyone_else_is_refused_alike",
                ),
            )
            for path in ("/notes", "/notes/close", "/notes/keys", "/notes/keys/end")
        ),
        (
            "POST",
            "/note",
            credited(
                "takes the key of one phone instead of a session (spec 148 step B); it adds a text to the "
                "list of that parent's journal and answers with a fixed sentence, never with a record",
                "test_care_captures.py::test_the_key_opens_nothing_else",
                "test_care_captures.py::test_an_unknown_key_is_refused_and_leaves_no_row",
            ),
        ),
        (
            "POST",
            "/draft",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_journal.py::test_the_draft_is_stateless_and_leaves_no_text_anywhere",
            ),
        ),
        (
            "POST",
            "/confirm",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_journal.py::test_revocation_denies_an_existing_session_for_reads_and_writes",
            ),
        ),
        (
            "POST",
            "/entries/{entry_id}/read",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_journal.py::test_membership_of_one_journal_gives_nothing_in_another",
            ),
        ),
        (
            "POST",
            "/entries/{entry_id}/history",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_journal.py::test_same_merges_only_supplied_fields_and_keeps_both_contributions",
            ),
        ),
        (
            "POST",
            "/entries/{entry_id}/correct",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_journal.py::test_corrections_append_history_merge_only_supplied_fields_and_guard_the_revision",
            ),
        ),
        (
            "POST",
            "/entries/{entry_id}/void",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_journal.py::test_a_voided_entry_leaves_timeline_latest_and_duplicate_checks_but_stays_in_history",
            ),
        ),
        (
            "POST",
            "/import/preview",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_import.py::test_only_active_members_with_the_parent_scope_can_import",
            ),
        ),
        (
            "POST",
            "/import/confirm",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_import.py::test_revocation_denies_an_existing_session_before_and_after_a_preview",
            ),
        ),
        (
            "POST",
            "/import/reviewed/preview",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_reviewed.py::test_only_current_parent_members_can_check_or_save_a_reviewed_file",
            ),
        ),
        (
            "POST",
            "/import/reviewed/confirm",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_reviewed.py::test_only_current_parent_members_can_check_or_save_a_reviewed_file",
            ),
        ),
        (
            "POST",
            "/export",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_export.py::test_export_refuses_everyone_who_is_not_an_active_parent_member",
                "test_care_export.py::test_a_revoked_parent_is_refused_the_export_with_a_live_session",
            ),
        ),
        (
            "POST",
            "/vaccines",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_vaccines.py::test_everyone_else_is_refused_alike",
            ),
        ),
        (
            "POST",
            "/foods",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_food_history.py::test_everyone_else_is_refused_alike",
            ),
        ),
        (
            "POST",
            "/nights",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_nights_route.py::test_everyone_else_is_refused",
            ),
        ),
        (
            "POST",
            "/reminders",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_reminders.py::test_everyone_else_is_refused_every_reminder_route",
            ),
        ),
        (
            "POST",
            "/reminders/mark",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_reminders.py::test_everyone_else_is_refused_every_reminder_route",
            ),
        ),
        (
            "POST",
            "/plans",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_reminders.py::test_everyone_else_is_refused_every_reminder_route",
            ),
        ),
        (
            "POST",
            "/plans/history",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_reminders.py::test_everyone_else_is_refused_every_reminder_route",
            ),
        ),
        (
            "POST",
            "/doses",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_reminders.py::test_everyone_else_is_refused_every_reminder_route",
            ),
        ),
        (
            "POST",
            "/foods/decide",
            credited(
                CARE_REASON,
                CARE_ACCESS,
                "test_care_food_history.py::test_nobody_else_can_decide_about_a_food",
            ),
        ),
    ],
)
group(
    "/api/v1/tasks",
    [
        ("POST", "", swept("tasks", "create")),
        ("POST", "/query", swept("tasks", "listing")),
        ("POST", "/export", swept("tasks", "export")),
        ("POST", "/{identifier}/read", swept("tasks", "read")),
        ("POST", "/{identifier}/history", swept("tasks", "history")),
        ("POST", "/{identifier}/correct", swept("tasks", "mutation:correct")),
        ("POST", "/{identifier}/transition", swept("tasks", "mutation:transition")),
        ("POST", "/{identifier}/forget", swept("tasks", "mutation:forget")),
        ("POST", "/{identifier}/delegate", swept("tasks", "mutation:delegate")),
        (
            "POST",
            "/recipients",
            excluded(
                "a name directory of shared-scope holders for delegation; reads no stored record "
                "and is covered by test_routine_delegation.py"
            ),
        ),
    ],
)

# Spec 089: history exports.
add("POST", "/api/v1/approvals/export", swept("approvals", "export"))
add(
    "POST",
    "/api/v1/notifications/export",
    credited(
        "asserts a holder of the same scope and a missing id get the identical 404, a user without the "
        "scope 403, a revoked session 401 and a bad CSRF 403, with a really delivered notification seeded; "
        "SQLite only here, restricted role in integration/test_history_portability_postgres.py",
        "test_history_portability_matrix.py::test_notification_export_scope_denial_parity",
    ),
)


def classified(operations):
    """The static entries plus every registered Work operation, excluded with the boundary statement.
    Returns a new dictionary each call."""
    entries = dict(ENTRIES)
    for method, path in operations:
        if path.startswith("/api/v1/work"):
            assert (method, path) not in entries, (method, path)
            entries[(method, path)] = excluded(WORK_REASON)
    return entries


# Routes whose request body can turn the listing into a search (spec 101). The route keeps its one
# classification above; the search branch is swept by this second adapter.
SEARCH_VARIANTS = {
    ("POST", "/api/v1/approvals/query"): "approval-search",
    ("POST", "/api/v1/calendars/query"): "calendar-search",
    ("POST", "/api/v1/routines/query"): "routine-search",
}


NOT_PAGINATED = {
    "view": "a single bounded snapshot (a briefing); it has no cursor",
    "by_id": "a by-ID operation: its pages, where it has any, are the record's own revisions, "
    "so no other holder's record can occupy a position in the sequence",
    "history": "paged per record by revision; the sequence belongs to one record, so no other "
    "holder's record can occupy a position in it",
    "export_one": "an export of one record's revisions, paged per record by revision",
}
NOT_COVERED_BOUNDARY = {
    "discovery": "uncovered limitation: the listing orders by a computed score and then the id, "
    "so a key can be placed relative to a boundary only through the score; multi-page walks, foreign "
    "cursor replay and exact visible sets are swept, positions around the boundary are not placed",
}


def pagination(entries):
    """For every swept listing, export or view route, how its pagination is covered:
    ``boundary`` (page-boundary cases with foreign keys beside every boundary), ``not applicable``
    (with the reason) or ``uncovered limitation``. Routes without pagination in this suite's sense
    are not listed."""
    out = {}
    for key, entry in entries.items():
        if entry.kind != "swept":
            continue
        kind, _, _ = entry.what.partition(":")
        if kind in {"listing", "export"}:
            out[key] = (
                ("uncovered limitation", NOT_COVERED_BOUNDARY[entry.adapter])
                if entry.adapter in NOT_COVERED_BOUNDARY
                else ("boundary", entry.adapter)
            )
        elif kind == "view":
            out[key] = (
                ("uncovered limitation", NOT_COVERED_BOUNDARY[entry.adapter])
                if entry.adapter in NOT_COVERED_BOUNDARY
                else ("not applicable", NOT_PAGINATED["view"])
            )
        elif kind in {"history", "export_one"}:
            out[key] = ("not applicable", NOT_PAGINATED["history"])
    return out
