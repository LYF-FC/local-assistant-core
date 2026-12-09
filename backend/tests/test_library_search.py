"""Spec 091 literal search over Memory and Work note libraries; synthetic data only."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from test_memory import create, patch, signin
from test_work_access import URL, setup_work

from app import identity
from app.manage import set_scope
from app.models import AuditEvent, User

QUERY = "/api/v1/memory/query"


def search(client, headers, **body):
    return client.post(QUERY, headers=headers, json=body)


def ids(response):
    assert response.status_code == 200, response.text
    return {row["id"] for row in response.json()["items"]}


def grant(store, slug, scope, on=True):
    with store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == slug)), scope, on)


def test_literal_case_insensitive_match_over_title_content_and_kind(auth_client):
    headers = signin(auth_client)
    title = create(auth_client, headers, title="Synthetic Needle heading").json()["id"]
    body = create(
        auth_client, headers, content={"steps": ["first", {"note": "deep NEEDLE é 50%_"}]}
    ).json()["id"]
    kind = create(auth_client, headers, kind="procedure", assessment="tentative").json()["id"]
    create(auth_client, headers, content={"needlekey": "other"})
    response = search(auth_client, headers, search="needle")
    assert ids(response) == {title, body}
    assert ids(search(auth_client, headers, search="É 50%_")) == {body}
    assert ids(search(auth_client, headers, search="proced")) == {kind}
    assert ids(search(auth_client, headers, search="n__dle")) == set()
    assert ids(search(auth_client, headers, search="needle", kind="procedure")) == set()
    # Hits are metadata only.
    for row in response.json()["items"]:
        assert "title" in row and not {"content", "source_reference"} & set(row)
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("needle", ["", "   "])
def test_blank_search_is_the_default_listing(auth_client, needle):
    headers = signin(auth_client)
    created = {create(auth_client, headers).json()["id"] for _ in range(3)}
    assert ids(search(auth_client, headers, search=needle)) == created


def test_forgotten_expired_and_superseded_content_never_matches(auth_client, monkeypatch):
    headers = signin(auth_client)
    now = identity.now_utc()
    forgotten = create(auth_client, headers, title="needle forgotten").json()
    auth_client.post(
        f"/api/v1/memory/{forgotten['id']}/forget",
        headers=headers,
        json={"expected_revision": 1},
    )
    corrected = create(auth_client, headers, title="needle before correction").json()
    assert patch(auth_client, headers, corrected, title="replaced").status_code == 200
    expiry = (now + timedelta(seconds=60)).isoformat()
    create(auth_client, headers, title="needle expiring", expires_at=expiry)
    monkeypatch.setattr(identity, "now_utc", lambda: now + timedelta(seconds=61))
    assert ids(search(auth_client, headers, search="needle")) == set()


def test_private_content_is_owner_only_and_admin_is_not_authority(auth_client, auth_store):
    bob = signin(auth_client, "bob")
    private = create(auth_client, bob, scope="finance_private", title="needle private").json()
    found = search(auth_client, bob, search="needle", scope="finance_private")
    assert ids(found) == {private["id"]}
    grant(auth_store, "alice", "finance_private")
    grant(auth_store, "alice", "technical_admin")
    alice = signin(auth_client)
    assert ids(search(auth_client, alice, search="needle")) == set()
    assert ids(search(auth_client, alice, search="needle", scope="finance_private")) == set()
    denied = search(auth_client, alice, search="needle", scope="technical_admin")
    assert denied.status_code == 403 and "items" not in denied.json()


def test_shared_results_follow_the_current_grant_and_revocation(auth_client, auth_store):
    headers = signin(auth_client)
    shared = create(auth_client, headers, title="needle shared").json()["id"]
    grant(auth_store, "bob", "household_shared")
    bob = signin(auth_client, "bob")
    found = search(auth_client, bob, search="needle", scope="household_shared")
    assert ids(found) == {shared}
    grant(auth_store, "bob", "household_shared", False)
    denied = search(auth_client, bob, search="needle", scope="household_shared")
    assert denied.status_code == 403 and "items" not in denied.json()
    assert ids(search(auth_client, bob, search="needle")) == set()


def test_pages_follow_the_cursor_over_matches_only(auth_client):
    headers = signin(auth_client)
    wanted = set()
    for index in range(27):
        wanted.add(create(auth_client, headers, title=f"needle {index}").json()["id"])
        if index % 9 == 0:
            create(auth_client, headers, title="unrelated")
    first = search(auth_client, headers, search="needle")
    cursor = first.json()["next_cursor"]
    assert len(ids(first)) == 25 and cursor
    second = search(auth_client, headers, search="needle", after=cursor)
    assert second.json()["next_cursor"] is None
    assert ids(first) | ids(second) == wanted and len(ids(second)) == 2
    assert "total" not in first.json()


@pytest.mark.parametrize(
    "body",
    [
        {"search": "x" * 161},
        {"search": "a\u0000b"},
        {"limit": 26},
        {"limit": 0},
        {"limit": True},
        {"kind": "unknown"},
        {"after": "not-a-uuid"},
        {"include_forgotten": True},
    ],
)
def test_strict_bounded_memory_query_body(auth_client, body):
    response = auth_client.post(QUERY, headers=signin(auth_client), json=body)
    assert response.status_code == 422 and response.json() == {"detail": "Invalid request"}


def test_session_csrf_origin_audit_and_failure(auth_client, auth_store, monkeypatch):
    assert auth_client.post(QUERY, json={}).status_code == 401
    headers = signin(auth_client)
    create(auth_client, headers, title="private-needle-text")
    assert auth_client.post(QUERY, json={}).status_code == 403
    foreign = dict(headers, Origin="https://unapproved.invalid")
    assert search(auth_client, foreign).status_code == 403
    assert ids(search(auth_client, headers, search="private-needle-text"))
    with auth_store() as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "memory.query")).all()
        assert [event.metadata_json for event in events] == [{"returned": 1}]

    def fail(*args, **kwargs):
        raise SQLAlchemyError("synthetic failure")

    monkeypatch.setattr(identity, "audit", fail)
    response = search(auth_client, headers, search="private-needle-text")
    assert response.status_code == 503 and "items" not in response.json()


def test_work_note_query_identity_scope_and_unavailable_default(auth_client, auth_store):
    workspaces = setup_work(auth_store)
    url = f"{URL}/{workspaces['synthetic-team-a']}/notes/query"
    assert auth_client.post(url, json={}).status_code == 401
    headers = signin(auth_client)
    assert auth_client.post(url, json={}).status_code == 403
    response = auth_client.post(url, json={"search": "needle"}, headers=headers)
    assert response.status_code == 503
    assert response.json() == {"detail": "Synthetic notes unavailable"}
    assert response.headers["cache-control"] == "no-store"
    other = f"{URL}/{workspaces['synthetic-team-b']}/notes/query"
    assert auth_client.post(other, json={}, headers=headers).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"search": "x" * 161},
        {"search": "a\u0000b"},
        {"limit": 26},
        {"limit": True},
        {"section": "sources"},
        {"actor_id": str(uuid4())},
    ],
)
def test_strict_bounded_work_query_body(auth_client, auth_store, body):
    workspaces = setup_work(auth_store)
    url = f"{URL}/{workspaces['synthetic-team-a']}/notes/query"
    response = auth_client.post(url, json=body, headers=signin(auth_client))
    assert response.status_code == 422 and response.json() == {"detail": "Invalid request"}
