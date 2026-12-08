"""Spec 085 characterisation of MVP Gate 8, "offline and model failure" (S1-S4).

These tests describe what the merged system does today; they change no behaviour. Disposable
PostgreSQL, restricted runtime role, synthetic only. The outages are *simulated*: a closed loopback
port for the answer service, a provider factory that raises for the calendar, an in-memory
destination that raises for filing, and an injected ``ENOSPC`` for capacity. No network, disk, NAS
or model is really stopped or filled. "FINDING Fn" marks a limit listed in the spec; an assertion
next to it pins today's behaviour, it does not endorse it.
"""

import errno
import socket
from contextlib import contextmanager
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from folder_support import enable_folder, folder_request, pdf_source, release_writes
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool
from test_calendar_sync import series_item
from test_calendar_sync_postgres import api_source, pg  # noqa: F401
from test_calendars import create as create_calendar
from test_document_answers import ask, enabled, reviewed
from test_filing import body
from test_filing_fence_postgres import due, snap
from test_filing_folder_postgres import next_row, retire_folder_rows, state_of  # noqa: F401
from test_filing_postgres import forget_owned_test_sources, requested  # noqa: F401
from test_manual_tasks import create as create_task
from test_mvp01_bad_connection_postgres import delivered_events, run_child
from test_task_reminders_postgres import only_pass, setup

from app import (
    calendar_codes,
    calendar_view,
    filing,
    filing_worker,
    folder_destination,
    identity,
    operations,
)
from app import calendar_provider as provider_module
from app import calendar_sync as sync
from app.config import settings
from app.manage import set_scope
from app.models import (
    AuditEvent,
    CalendarChange,
    CalendarSyncState,
    FilingExecution,
    TaskReminder,
    User,
)

pytestmark = pytest.mark.integration


class OutageDestination(filing.SyntheticDestination):
    """In-memory destination with two switches: unreachable, or reachable but out of capacity."""

    def __init__(self):
        super().__init__()
        self.offline = self.full = False
        self.put_calls = 0

    def put(self, key, path, sha256, size):
        self.put_calls += 1
        if self.offline:
            raise ConnectionError("synthetic outage")
        if self.full:
            raise OSError(errno.ENOSPC, "synthetic capacity exhausted")
        return super().put(key, path, sha256, size)

    def lookup(self, key):
        if self.offline:
            raise ConnectionError("synthetic outage")
        return super().lookup(key)


def calendar_offline(ref):
    raise provider_module.ProviderUnavailable("synthetic outage")


def stop_answer_service(monkeypatch):
    """Point the real adapter at a loopback port where nothing listens (a stopped service)."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    enabled(monkeypatch)
    monkeypatch.setattr(settings, "ollama_url", f"http://127.0.0.1:{port}")


def reviewed_unique_source(client, h):
    """A reviewed source that only this test's question can match in the shared scope."""
    term = "zz" + uuid4().hex
    reviewed(client, h, text=f"Synthetic invoice\n{term} TOTAL 123.45")
    return f"What is {term}?"


@contextmanager
def fresh(admin):
    """A brand-new unpooled connection: nothing seen here comes from a worker's session."""
    engine = create_engine(admin.kw["bind"].url, poolclass=NullPool)
    try:
        with sessionmaker(bind=engine)() as db:
            yield db
    finally:
        engine.dispose()


def operations_post(client, h, admin, uid, path):
    with admin.begin() as db:
        set_scope(db, db.get(User, uid), "technical_admin", True)
    response = client.post(
        f"/api/v1/operations/{path}", headers=h, json={"scope": "technical_admin"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def observed(admin, queue, kind, identifier, column):
    """Does the operations observer's own rule for ``queue``/``kind`` select this exact row?"""
    rules = operations.work_queries(identity.now_utc() - operations.WORK_GRACE)
    with fresh(admin) as db:
        return any(
            db.scalar(select(query.where(column == identifier).exists()))
            for query in rules[queue][kind]
        )


def later(monkeypatch, seconds):
    moment = identity.now_utc() + timedelta(seconds=seconds)
    monkeypatch.setattr(identity, "now_utc", lambda: moment)


def briefing(client, h, **extra):
    response = client.post(
        "/api/v1/calendars/briefing",
        headers=h,
        json={
            "scope": "member_a_private",
            "day": date(2026, 3, 15).isoformat(),
            "timezone": "Europe/Paris",
            **extra,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def private_source(pg):  # noqa: F811
    """A source in a scope only this test's user sees: the briefing reads at most 25 per scope."""
    with pg.admin.begin() as db:
        set_scope(db, db.get(User, pg.user), "member_a_private", True)
    made = create_calendar(pg.client, pg.headers, scope="member_a_private")
    assert made.status_code in {200, 201}, made.text
    source = UUID(made.json()["id"])
    chosen = SimpleNamespace(scope="member_a_private", provider_ref="household")
    with pg.maker.begin() as db:
        assert sync.declare(db, pg.token, pg.headers["X-CSRF-Token"], source, chosen).status == 200
    return source


# ------------------------------------------------------------------ S1: inference stopped
@pytest.mark.parametrize("point", ["before_commit", "after_commit"])
def test_s1_a_stopped_model_does_not_stop_deterministic_reminder_delivery(
    scenario, runtime_engine, monkeypatch, point
):
    client, h, admin, _, _, row = setup(scenario, monkeypatch)
    question = reviewed_unique_source(client, h)
    stop_answer_service(monkeypatch)
    assert ask(client, h, question=question).json()["status"] == "unavailable"
    run_child(row, point)  # a real worker process, SIGKILLed on either side of its commit
    expected = "delivered" if point == "before_commit" else "skipped"
    assert only_pass(runtime_engine, row) == expected
    assert only_pass(runtime_engine, row) == "skipped"
    with fresh(admin) as db:
        assert db.get(TaskReminder, UUID(row["id"])).state == "delivered"
    assert delivered_events(admin, row["id"]) == 1
    assert create_task(client, h, title="Synthetic manual record").status_code in {200, 201}


def test_s1_the_document_answer_is_unavailable_with_excerpts_and_nothing_fabricated(
    scenario, monkeypatch
):
    client, h, _, admin, uid = scenario
    question = reviewed_unique_source(client, h)
    # Control: the same adapter really opens a connection to the configured address.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        enabled(monkeypatch)
        port = listener.getsockname()[1]
        monkeypatch.setattr(settings, "ollama_url", f"http://127.0.0.1:{port}")
        assert ask(client, h, question=question).json()["status"] == "unavailable"
        listener.accept()[0].close()  # times out if nothing ever connected
    stop_answer_service(monkeypatch)
    response = ask(client, h, question=question)  # same adapter, now nothing listens
    assert response.status_code == 200, response.text
    value = response.json()
    assert value["status"] == "unavailable" and value["passages"] == []
    assert value["model_invoked"] is False and value["execution_allowed"] is False
    assert len(value["sources"]) == 1 and "TOTAL 123.45" in value["sources"][0]["text"]
    with fresh(admin) as db:
        events = set(
            db.scalars(
                select(AuditEvent.event_type).where(
                    AuditEvent.initiator_id == str(uid), AuditEvent.event_type.like("answers.%")
                )
            )
        )
    assert events == {"answers.prepared", "answers.unavailable"}


def test_s1_operational_status_still_answers_but_does_not_notice_the_stopped_model(
    scenario, monkeypatch
):
    client, h, _, admin, uid = scenario
    stop_answer_service(monkeypatch)
    overview = operations_post(client, h, admin, uid, "read")
    states = {item["key"]: item["state"] for item in overview["components"]}
    assert states["api"] == states["database"] == "observed"
    # FINDING F1: configuration is reported, the service is never probed.
    assert states["local_answers"] == "configured_unverified"
    assert states["workers"] == "unknown"
    work = operations_post(client, h, admin, uid, "work-status")
    assert [q["key"] for q in work["queues"]] == list(operations.WORK_QUEUES)


# ------------------------------------------------------------------ S2: stale data, queued work
def test_s2_an_offline_calendar_keeps_last_known_events_and_says_unavailable_in_version_2(pg):  # noqa: F811
    source = private_source(pg)
    pg.writer.append([series_item()])
    assert pg.sync(source)["outcome"] == "ok"
    synced = pg.state(source)
    # With no attempt at all (nothing ran), age alone turns the source stale only after 24 hours.
    aged = identity.aware(synced.last_success_at)
    assert calendar_view.provider_state(synced, aged + timedelta(hours=23)) == "available"
    assert calendar_view.provider_state(synced, aged + timedelta(hours=25)) == "stale"

    pg.clock.advance(seconds=1)
    assert pg.sync(source, factory=calendar_offline)["outcome"] == "retry_wait"
    state = pg.state(source)
    assert state.last_error_code == "provider_unavailable" and state.next_attempt_at is not None
    assert (state.cursor, state.applied_seq) == (synced.cursor, synced.applied_seq)
    assert state.last_success_at == synced.last_success_at

    second = briefing(pg.client, pg.headers, horizon_days=calendar_codes.BRIEFING_HORIZON_DAYS)
    (entry,) = [c for c in second["calendars"] if c["id"] == str(source)]
    assert entry["source_state"] == "unavailable" and entry["as_of"] is not None
    events = [e for e in second["events"] if e["source_id"] == str(source)]
    assert events and {e["source_state"] for e in events} == {"unavailable"}
    # FINDING F2: the boolean `stale` stays false for 24 hours, and version 1 has nothing else.
    assert entry["stale"] is False
    (first,) = [c for c in briefing(pg.client, pg.headers)["calendars"] if c["id"] == str(source)]
    assert first["stale"] is False and "source_state" not in first
    # FINDING F3: the operations observer does not look at calendar sync at all.
    work = operations_post(pg.client, pg.headers, pg.admin, pg.user, "work-status")
    assert "calendar_sync" in work["not_observed"]


def test_s2_filing_waits_as_pending_then_as_unknown_and_is_never_rewritten_blindly(
    scenario, runtime_engine, monkeypatch
):
    client, h, _, admin, uid = scenario
    maker, _, _doc, _receipt, _path, row = requested(scenario, runtime_engine)
    # No worker pass: the work is simply queued, and the observer can see it once past its grace.
    later(monkeypatch, 200)
    queued = snap(admin, row)
    assert queued["state"] == "pending" and queued["attempts"] == 0
    assert observed(admin, "filing", "overdue", row.id, FilingExecution.id)
    work = operations_post(client, h, admin, uid, "work-status")
    states = {q["key"]: q["state"] for q in work["queues"]}
    assert states["filing"] in {"overdue", "stalled"}  # household-wide: no row is identified

    destination = OutageDestination()
    destination.offline = True
    assert filing_worker.process(maker, row, destination) == "unknown"
    for _ in range(filing.MAX_ATTEMPTS + 1):
        due(admin, row)
        assert filing_worker.process(maker, row, destination) == "unknown"
    held = snap(admin, row)
    assert held["state"] == "unknown" and held["reason"] == "ambiguous_outcome"
    assert held["attempts"] == 1 and destination.put_calls == 1 and destination.files == {}
    listed = client.post(
        "/api/v1/filing/query", headers=h, json={"scope": "household_shared", "state": "unknown"}
    )
    assert listed.status_code == 200, listed.text
    assert str(row.id) in {item["id"] for item in listed.json()["items"]}


# ------------------------------------------------------------------ S3: capacity exhausted
def test_s3_a_full_destination_ends_failed_and_stays_failed_after_space_returns(
    scenario, runtime_engine, monkeypatch
):
    client, h, _, admin, _ = scenario
    maker, _, doc, receipt, _path, row = requested(scenario, runtime_engine)
    destination = OutageDestination()
    destination.full = True
    outcomes = []
    for _ in range(filing.MAX_ATTEMPTS):
        outcomes.append(filing_worker.process(maker, row, destination))  # any raise is ambiguous
        due(admin, row)
        outcomes.append(filing_worker.process(maker, row, destination))  # lookup says absent
    assert outcomes == ["unknown", "retried", "unknown", "retried", "unknown", "failed"]
    final = snap(admin, row)
    # FINDING F4: no paused state and no capacity reason; the end is the generic exhausted one.
    assert final["state"] == "failed" and final["reason"] == "attempts_exhausted"
    assert destination.files == {}
    listed = client.post(
        "/api/v1/filing/query", headers=h, json={"scope": "household_shared", "state": "failed"}
    )
    assert str(row.id) in {item["id"] for item in listed.json()["items"]}
    # FINDING F5: space returns, nothing resumes, and the same plan only replays the failed request.
    destination.full = False
    later(monkeypatch, 200)
    assert filing_worker.process(maker, row, destination) == "skipped"
    assert destination.put_calls == filing.MAX_ATTEMPTS and destination.files == {}
    again = client.post("/api/v1/filing/request", headers=h, json=body(doc, receipt))
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert again.json()["filing"]["state"] == "failed"
    # FINDING F6: a failed filing is in no operations queue.
    for kind in ("overdue", "stalled"):
        assert not observed(admin, "filing", kind, row.id, FilingExecution.id)


def test_s3_the_pilot_folder_maps_no_space_to_bounded_retries_then_failed(
    scenario, runtime_engine, monkeypatch, tmp_path
):
    client, h, _, admin, _ = scenario
    doc, receipt, path, raw = pdf_source(client, h, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path, raw)
    release_writes(admin, folder, root_id)
    created = folder_request(client, h, doc, receipt)
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    maker = sessionmaker(bind=runtime_engine, expire_on_commit=False)

    staged = []

    def no_space(self, efd, proof, data):
        staged.append(proof)
        raise OSError(errno.ENOSPC, "synthetic capacity exhausted")

    monkeypatch.setattr(folder_destination.FolderDestination, "stage", no_space)
    destination = folder_destination.FolderDestination(folder, root_id)
    outcomes = []
    for _ in range(filing.MAX_ATTEMPTS):
        outcomes.append(filing_worker.process(maker, next_row(admin, identifier), destination))
        if outcomes[-1] == "retried":
            waiting = state_of(admin, identifier)
            assert waiting["state"] == "pending" and waiting["reason"] == "transient_error"
            due(admin, next_row(admin, identifier))
    assert outcomes == ["retried", "retried", "failed"]
    assert len(staged) == filing.MAX_ATTEMPTS  # the injected error was reached every time
    final = state_of(admin, identifier)
    assert final["state"] == "failed" and final["reason"] == "attempts_exhausted"
    assert not (folder / path).exists()
    overview = operations_post(client, h, admin, scenario[4], "read")
    states = {item["key"]: item["state"] for item in overview["components"]}
    assert states["storage_capacity"] == "unknown"  # FINDING F7: capacity is never observed


# ------------------------------------------------------------------ S4: recovery, no duplicates
def test_s4_restoring_everything_drains_the_waiting_work_exactly_once(
    pg,  # noqa: F811
    scenario,
    runtime_engine,
    monkeypatch,
):
    client, h, admin, _, _, reminder = setup(scenario, monkeypatch)
    maker, _, _doc, _receipt, path, row = requested(scenario, runtime_engine)
    question = reviewed_unique_source(client, h)
    _source_row, source = api_source(pg)
    pg.writer.append([series_item()])
    assert pg.sync(source)["outcome"] == "ok"

    # Everything goes away at once; the deterministic reminder is delivered anyway.
    stop_answer_service(monkeypatch)
    destination = OutageDestination()
    destination.offline = True
    pg.writer.append([series_item("s2", 1)])  # a change made while Butler cannot fetch it
    pg.clock.advance(seconds=1)
    assert pg.sync(source, factory=calendar_offline)["outcome"] == "retry_wait"
    assert filing_worker.process(maker, row, destination) == "unknown"
    assert only_pass(runtime_engine, reminder) == "delivered"
    assert ask(client, h, question=question).json()["status"] == "unavailable"

    # Dependencies return.
    destination.offline = False
    monkeypatch.setattr(
        "app.answer_adapter.select_passages",
        lambda *args: {
            "status": "selected",
            "invoked": True,
            "selection": {"status": "insufficient", "passages": []},
        },
    )
    assert ask(client, h, question=question).json()["status"] == "insufficient"
    due(admin, row)
    assert filing_worker.process(maker, row, destination) == "retried"
    assert filing_worker.process(maker, row, destination) == "filed"
    pg.clock.advance(seconds=calendar_codes.BACKOFF_SECONDS[0] + 1)
    recovered = pg.sync(source)  # automatic: not an explicit owner request
    assert (recovered["outcome"], recovered["changes"]) == ("ok", 1)

    # A second round of every pass changes nothing.
    assert filing_worker.process(maker, row, destination) == "skipped"
    assert only_pass(runtime_engine, reminder) == "skipped"
    pg.clock.advance(seconds=1)
    assert pg.sync(source)["changes"] == 0

    assert destination.put_calls == 2 and destination.writes == 1
    assert list(destination.files) == [path]
    assert delivered_events(admin, reminder["id"]) == 1
    assert snap(admin, row)["operations"].count("filed") == 1
    with fresh(admin) as db:
        assert db.get(FilingExecution, row.id).state == "filed"
        assert db.get(TaskReminder, UUID(reminder["id"])).state == "delivered"
        assert db.get(CalendarSyncState, source).status == "ok"
        sequences = db.scalars(
            select(CalendarChange.seq).where(CalendarChange.source_id == source)
        ).all()
    assert sorted(sequences) == [1, 2]


def test_s4_a_calendar_outage_longer_than_the_retry_budget_needs_an_owner_sync(pg):  # noqa: F811
    _row, source = api_source(pg)
    pg.writer.append([series_item()])
    assert pg.sync(source)["outcome"] == "ok"
    outcomes = []
    for _ in range(calendar_codes.RETRY_ATTEMPTS_MAX):
        pg.clock.advance(seconds=calendar_codes.BACKOFF_SECONDS[-1] + 1)
        outcomes.append(pg.sync(source, factory=calendar_offline)["outcome"])
    assert outcomes == ["retry_wait"] * (calendar_codes.RETRY_ATTEMPTS_MAX - 1) + ["failed"]
    # FINDING F8: the provider is back, but the scheduled path never tries a failed source again.
    pg.writer.append([series_item("s2", 1)])
    pg.clock.advance(days=1)
    skipped = pg.sync(source)
    assert (skipped["outcome"], skipped["reason"]) == ("skipped", "failed")
    with pg.maker() as db:
        assert source not in sync.candidates(db)
    explicit = pg.sync(source, explicit=True)
    assert (explicit["outcome"], explicit["changes"]) == ("ok", 1)
    with fresh(pg.admin) as db:
        sequences = db.scalars(
            select(CalendarChange.seq).where(CalendarChange.source_id == source)
        ).all()
    assert sorted(sequences) == [1, 2]
