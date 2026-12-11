"""Spec 101 literal search over calendar events, routines and approvals. Synthetic data only."""

from datetime import timedelta
from uuid import UUID

import pytest
from conftest import SYNTHETIC_PASSWORD
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from test_calendar_sync import force_state, make_world, override_item, series_item
from test_calendars import call as calendar_call
from test_calendars import create as new_calendar
from test_calendars import occurrence
from test_calendars import window as calendar_window
from test_memory import signin
from test_routines import values as routine_values

from app import identity
from app.manage import provision, set_scope
from app.models import AuditEvent, User

CALENDARS = "/api/v1/calendars/query"
ROUTINES = "/api/v1/routines/query"
APPROVALS = "/api/v1/approvals/query"
LIBRARIES = (CALENDARS, ROUTINES, APPROVALS)
# A term each library can match on the records ``seed_for`` creates.
TERMS = ((CALENDARS, "needle"), (ROUTINES, "needle"), (APPROVALS, "noop"))
AUDIT = {CALENDARS: "calendar.query", ROUTINES: "routines.query", APPROVALS: "approval.query"}
SHARED = "household_shared"


def find(client, headers, url, search="", scope=SHARED, **body):
    return client.post(url, headers=headers, json={"scope": scope, "search": search, **body})


def ids(response):
    assert response.status_code == 200, response.text
    return {row["id"] for row in response.json()["items"]}


def grant(store, slug, scope, on=True):
    with store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == slug)), scope, on)


def routine(client, headers, **changes):
    today = identity.now_utc().date()
    body = routine_values(
        starts_on=(today + timedelta(days=1)).isoformat(),
        ends_on=(today + timedelta(days=4)).isoformat(),
        **changes,
    )
    response = client.post(
        "/api/v1/routines", headers=headers, json={**body, "authorize_future_tasks": True}
    )
    assert response.status_code == 201, response.text
    return response.json()


def calendar(client, headers, *events, scope=SHARED, label="Synthetic calendar"):
    row = new_calendar(client, headers, scope=scope, label=label).json()
    window = calendar_window(events=list(events))
    response = calendar_call(client, headers, row, "import", window=window)
    assert response.status_code == 200, response.text
    return response.json()


def titled(uid, title, **changes):
    return occurrence(uid=uid, title=title, **changes)


def approval(client, headers, scope=SHARED, note="synthetic-secret-payload"):
    response = client.post(
        "/api/v1/approvals", headers=headers, json={"scope": scope, "payload": {"note": note}}
    )
    assert response.status_code == 201, response.text
    return response.json()


def seed_for(client, headers, url, scope):
    if url == ROUTINES:
        return routine(client, headers, scope=scope, title="needle")["id"]
    if url == CALENDARS:
        return calendar(client, headers, titled("a", "needle"), scope=scope)["id"]
    return approval(client, headers, scope=scope)["id"]


def test_routine_search_matches_title_and_details_only(auth_client):
    headers = signin(auth_client)
    title = routine(auth_client, headers, title="Synthetic NEEDLE routine")["id"]
    details = routine(auth_client, headers, details="deep needle é 50%_")["id"]
    routine(auth_client, headers, source_reference="needle reference only")
    response = find(auth_client, headers, ROUTINES, "Needle")
    assert ids(response) == {title, details} and response.json()["search"] == "Needle"
    assert ids(find(auth_client, headers, ROUTINES, "É 50%_")) == {details}
    assert ids(find(auth_client, headers, ROUTINES, "n__dle")) == set()
    for hit in response.json()["items"]:
        assert hit["title"] and not {"data", "details", "source_reference"} & set(hit)
    assert "deep needle" not in response.text and "reference only" not in response.text


def test_forgotten_routines_never_match(auth_client):
    headers = signin(auth_client)
    row = routine(auth_client, headers, title="needle forgotten")
    response = auth_client.post(
        f"/api/v1/routines/{row['id']}/action",
        headers=headers,
        json={"scope": SHARED, "action": "forget", "expected_revision": row["revision"]},
    )
    assert response.status_code == 200, response.text
    assert ids(find(auth_client, headers, ROUTINES, "needle")) == set()


def test_calendar_search_matches_event_title_and_description(auth_client):
    headers = signin(auth_client)
    long = "synthetic description needle é 50%_"
    first = calendar(
        auth_client,
        headers,
        titled("a", "Synthetic NEEDLE visit"),
        titled("b", "Unrelated", description=long, status="cancelled"),
        titled("c", "Unrelated too"),
    )["id"]
    calendar(auth_client, headers, titled("d", "Other"), label="needle label only")
    response = find(auth_client, headers, CALENDARS, "needle")
    assert ids(response) == {first} and response.json()["search"] == "needle"
    [hit] = response.json()["items"]
    assert hit["match_count"] == 2
    assert [(m["title"], m["status"]) for m in hit["matches"]] == [
        ("Synthetic NEEDLE visit", "confirmed"),
        ("Unrelated", "cancelled"),
    ]
    assert all(set(m) == {"title", "status", "starts"} for m in hit["matches"])
    assert "data" not in hit and long not in response.text and "Unrelated too" not in response.text
    assert ids(find(auth_client, headers, CALENDARS, "É 50%_")) == {first}
    assert ids(find(auth_client, headers, CALENDARS, "n__dle")) == set()


def test_calendar_matches_are_bounded_and_replaced_or_forgotten_events_vanish(auth_client):
    headers = signin(auth_client)
    row = calendar(auth_client, headers, *(titled(str(i), f"needle {i}") for i in range(7)))
    [hit] = find(auth_client, headers, CALENDARS, "needle").json()["items"]
    assert (hit["match_count"], len(hit["matches"])) == (7, 5)
    replacement = calendar_window(
        events=[titled("z", "Replaced")],
        cursor="synthetic-cursor-2",
        fetched_at=identity.now_utc().isoformat(),
    )
    response = calendar_call(auth_client, headers, row, "import", window=replacement)
    assert response.status_code == 200, response.text
    row = response.json()
    assert ids(find(auth_client, headers, CALENDARS, "needle")) == set()
    assert ids(find(auth_client, headers, CALENDARS, "replaced")) == {row["id"]}
    assert calendar_call(auth_client, headers, row, "forget").status_code == 200
    assert ids(find(auth_client, headers, CALENDARS, "replaced")) == set()


def test_calendar_search_takes_no_display_range(auth_client):
    headers = signin(auth_client)
    window = {"day": "2026-10-25", "days": 2, "timezone": "Europe/Paris"}
    refused = find(auth_client, headers, CALENDARS, "needle", **window)
    assert refused.status_code == 422 and "items" not in refused.json()
    assert find(auth_client, headers, CALENDARS, "", **window).status_code == 200


def test_provider_calendar_search_matches_stored_series_and_override_titles(
    auth_client, auth_store, tmp_path, monkeypatch
):
    world = make_world(auth_store, tmp_path, monkeypatch)
    headers = signin(auth_client)
    source = world.source()
    moved = override_item(status="confirmed")
    moved["body"]["title"] = "Moved needle instance"
    world.writer.append([series_item(title="Series Needle"), moved])
    assert world.sync(source)["outcome"] == "ok"
    response = find(auth_client, headers, CALENDARS, "needle")
    assert ids(response) == {str(UUID(str(source)))}
    [hit] = response.json()["items"]
    assert hit["mode"] == "provider" and "occurrences" not in hit
    assert [m["title"] for m in hit["matches"]] == ["Series Needle", "Moved needle instance"]
    assert hit["matches"][0]["starts"].startswith("2026-03-15")
    assert ids(find(auth_client, headers, CALENDARS, "absent")) == set()


@pytest.mark.parametrize("blocked", [False, True])
def test_provider_calendar_read_carries_the_sync_state_of_its_search_hit(
    auth_client, auth_store, tmp_path, monkeypatch, blocked
):
    world = make_world(auth_store, tmp_path, monkeypatch)
    headers = signin(auth_client)
    source = world.source()
    world.writer.append([series_item(title="Series Needle")])
    assert world.sync(source)["outcome"] == "ok"
    if blocked:
        force_state(world, source, cursor="v1:99")
        assert world.sync(source)["outcome"] == "blocked"
    [hit] = find(auth_client, headers, CALENDARS, "needle").json()["items"]
    response = calendar_call(auth_client, headers, hit, "read")
    assert response.status_code == 200, response.text
    current = response.json()
    assert (current["mode"], current["sync"]) == ("provider", hit["sync"])
    assert current["sync"]["status"] == ("blocked" if blocked else "ok")
    assert current["sync"]["blocked_reason"] == ("cursor_invalid" if blocked else None)
    assert current["sync"]["last_success_at"] is not None
    # The summary only: no cursor, block detail, provider reference or synced event.
    assert set(current["sync"]) == {
        "status",
        "last_success_at",
        "blocked_reason",
        "last_error_code",
    }
    assert current["data"]["window"] is None and "Needle" not in response.text


def test_approval_search_matches_the_action_type_and_never_the_payload(auth_client):
    headers = signin(auth_client)
    record = approval(auth_client, headers, note="needle-secret")
    response = find(auth_client, headers, APPROVALS, "NOOP")
    assert ids(response) == {record["id"]} and response.json()["search"] == "NOOP"
    for secret in ("needle-secret", record["payload_hash"], record["policy_version"]):
        assert secret not in response.text
    for hidden in ("needle", "needle-secret", record["payload_hash"], "v_lidation", "%"):
        assert ids(find(auth_client, headers, APPROVALS, hidden)) == set()


def test_only_pending_approvals_match_and_export_takes_no_search(auth_client):
    headers = signin(auth_client)
    record = approval(auth_client, headers)
    binding = {key: record[key] for key in ("payload_hash", "policy_version")}
    url = f"/api/v1/approvals/{record['id']}/cancel"
    assert auth_client.post(url, headers=headers, json=binding).status_code == 200
    assert ids(find(auth_client, headers, APPROVALS, "noop")) == set()
    refused = auth_client.post(
        "/api/v1/approvals/export",
        headers=headers,
        json={"scope": SHARED, "search": "noop", "acknowledge_copy_limits": True},
    )
    assert refused.status_code == 422


@pytest.mark.parametrize("url", LIBRARIES)
@pytest.mark.parametrize("needle", ["", "   "])
def test_blank_search_is_the_unchanged_listing(auth_client, url, needle):
    headers = signin(auth_client)
    seed_for(auth_client, headers, url, SHARED)
    plain = auth_client.post(url, headers=headers, json={"scope": SHARED}).json()
    blank = find(auth_client, headers, url, needle).json()
    assert plain["items"] and "search" not in blank
    plain.pop("checked_at", None)
    blank.pop("checked_at", None)
    assert blank == plain


@pytest.mark.parametrize("url", LIBRARIES)
@pytest.mark.parametrize("search", ["x" * 161, "a\u0000b", 1, None])
def test_strict_bounded_search_field(auth_client, url, search):
    response = find(auth_client, signin(auth_client), url, search)
    assert response.status_code == 422 and response.json() == {"detail": "Invalid request"}


@pytest.mark.parametrize("url", LIBRARIES)
def test_search_of_160_characters_is_accepted(auth_client, url):
    assert ids(find(auth_client, signin(auth_client), url, "x" * 160)) == set()


@pytest.mark.parametrize(("url", "term"), TERMS)
def test_search_stays_in_the_granted_scope_and_follows_revocation(
    auth_client, auth_store, url, term
):
    grant(auth_store, "bob", SHARED)
    grant(auth_store, "alice", "member_a_private")
    alice = signin(auth_client)
    private = seed_for(auth_client, alice, url, "member_a_private")
    shared = seed_for(auth_client, alice, url, SHARED)
    assert ids(find(auth_client, alice, url, term, scope="member_a_private")) == {private}
    bob = signin(auth_client, "bob")
    assert ids(find(auth_client, bob, url, term)) == {shared}
    denied = find(auth_client, bob, url, term, scope="member_a_private")
    assert denied.status_code == 403 and "items" not in denied.json()
    grant(auth_store, "bob", SHARED, False)
    revoked = find(auth_client, bob, url, term)
    assert revoked.status_code == 403 and "items" not in revoked.json()


@pytest.mark.parametrize("url", [CALENDARS, ROUTINES])
def test_another_members_private_records_never_match(auth_client, auth_store, url):
    grant(auth_store, "alice", "member_a_private")
    alice = signin(auth_client)
    seed_for(auth_client, alice, url, "member_a_private")
    grant(auth_store, "bob", "member_a_private")
    bob = signin(auth_client, "bob")
    assert ids(find(auth_client, bob, url, "needle", scope="member_a_private")) == set()


@pytest.mark.parametrize(("url", "term"), TERMS)
def test_search_pages_follow_the_cursor_over_matches_only(auth_client, auth_store, url, term):
    wanted = set()
    if url == APPROVALS:
        headers = signin(auth_client)
        wanted = {approval(auth_client, headers)["id"] for _ in range(27)}
    else:
        # A creator holds at most ten calendars or routines, so three members share the work.
        with auth_store.begin() as db:
            provision(db, "carol", "Synthetic Carol", SYNTHETIC_PASSWORD, {SHARED})
        grant(auth_store, "bob", SHARED)
        for slug in ("alice", "bob", "carol"):
            headers = signin(auth_client, slug)
            wanted |= {seed_for(auth_client, headers, url, SHARED) for _ in range(9)}
            if url == ROUTINES:
                routine(auth_client, headers, title="unrelated")
            else:
                calendar(auth_client, headers, titled("a", "unrelated"))
    first = find(auth_client, headers, url, term)
    cursor = first.json()["next_cursor"]
    assert len(ids(first)) == 25 and cursor and "total" not in first.json()
    second = find(auth_client, headers, url, term, after=cursor)
    assert second.json()["next_cursor"] is None and len(ids(second)) == 2
    assert ids(first) | ids(second) == wanted


@pytest.mark.parametrize("url", LIBRARIES)
def test_search_session_csrf_audit_and_failure(auth_client, auth_store, url, monkeypatch):
    body = {"scope": SHARED, "search": "private-needle-text"}
    assert auth_client.post(url, json=body).status_code == 401
    headers = signin(auth_client)
    assert auth_client.post(url, json=body).status_code == 403
    foreign = dict(headers, Origin="https://unapproved.invalid")
    assert auth_client.post(url, headers=foreign, json=body).status_code == 403
    assert ids(find(auth_client, headers, url, "private-needle-text")) == set()
    with auth_store() as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.event_type == AUDIT[url])).all()
        assert [event.metadata_json["returned"] for event in events] == [0]
        every = db.scalars(select(AuditEvent)).all()
        assert not any("private-needle-text" in str(vars(event)) for event in every)

    def fail(*args, **kwargs):
        raise SQLAlchemyError("synthetic failure")

    monkeypatch.setattr(identity, "audit", fail)
    response = find(auth_client, headers, url, "private-needle-text")
    assert response.status_code == 503 and "items" not in response.json()
