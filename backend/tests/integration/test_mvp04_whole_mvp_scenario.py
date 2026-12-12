"""Spec 108: the whole MVP Gate 8 sequence ("offline and model failure") as one ordered scenario.

Tests only; no behaviour is changed. This reuses the Spec 085 synthetic fault harness (a closed
loopback port for the answer service, a provider factory that raises, an in-memory destination that
raises or reports no space) and runs its mechanisms in the order the gate names them, on a fresh
disposable database (the ``ws`` fixture) so that every durable count below is this test's alone:

    P0 healthy baseline -> P1 internet disconnected -> P2 inference stopped
    -> P3 capacity exhausted -> P4 everything restored, replayed, nothing duplicated.

All outages are *simulated*. Nothing is disconnected, stopped or filled for real, and no real
account, connector, model or host is touched. "FINDING" marks a limit recorded in the spec; an
assertion next to it pins today's behaviour, it does not endorse it.
"""

import json
import socket
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from calendar_synthetic_writer import SyntheticWriter
from sqlalchemy import func, select
from test_calendar_sync import Clock as CalendarClock
from test_calendar_sync import World, series_item
from test_document_answers import ask, enabled
from test_filing import body
from test_filing_fence_postgres import due, snap
from test_filing_postgres import manual_source
from test_manual_tasks import create as create_task
from test_manual_tasks import query as query_tasks
from test_mvp04_offline_model_failure_postgres import (
    OutageDestination,
    briefing,
    calendar_offline,
    fresh,
    later,
    observed,
    private_source,
    reviewed_unique_source,
    stop_answer_service,
)
from test_task_reminders import schedule
from test_task_reminders_postgres import only_pass, setup

from app import calendar_codes, filing, filing_worker, identity, operations
from app import calendar_sync as sync
from app.config import settings
from app.models import (
    AuditEvent,
    CalendarChange,
    CalendarSyncState,
    FilingExecution,
    FilingExecutionEvent,
    TaskReminder,
    TaskReminderEvent,
)

pytestmark = pytest.mark.integration

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


@pytest.fixture
def world(ws, tmp_path, monkeypatch):
    """The 085 calendar world, built on a fresh database instead of the shared migrated one."""
    clock = CalendarClock()
    monkeypatch.setattr(sync, "clock", clock)
    monkeypatch.setattr(settings, "calendar_synthetic_directory", tmp_path)
    built = World(ws.db.runtime, tmp_path, SyntheticWriter(tmp_path / "household.sqlite"), clock)
    built.client, built.headers, built.admin, built.user = (
        ws.client,
        ws.headers,
        ws.db.owner,
        ws.uid,
    )
    built.token = ws.client.cookies.get(identity.COOKIE)
    built.runtime_engine = ws.db.runtime_engine
    built.scenario = (ws.client, ws.headers, None, ws.db.owner, ws.uid)
    return built


# The answer adapter reaches the model through a separate child process (app.local_answer_transport),
# so a socket patch in this process cannot see its networking. The child is therefore started through
# this shim, which logs every connect address to a file (in pytest's temporary directory) and then runs
# the real transport module unchanged. The adapter's own stdin and environment are left as they are.
CHILD_SHIM = """
import json, runpy, socket, sys
log = sys.argv[1]
for name in ("connect", "connect_ex"):
    real = getattr(socket.socket, name)
    def wrapper(self, address, *args, _real=real, **kwargs):
        with open(log, "a") as handle:
            handle.write(json.dumps(address) + chr(10))
        return _real(self, address, *args, **kwargs)
    setattr(socket.socket, name, wrapper)
sys.argv = ["app.local_answer_transport"]
runpy.run_module("app.local_answer_transport", run_name="__main__")
"""


@contextmanager
def watched_sockets(monkeypatch, tmp_path):
    """Record every address connected to, by this process and by the answer transport child."""
    attempts = []
    log = tmp_path / "child-connects.log"
    log.write_text("")
    real_popen = subprocess.Popen

    def popen(argv, *args, **kwargs):
        if list(argv)[1:] != ["-m", "app.local_answer_transport"]:
            return real_popen(argv, *args, **kwargs)  # unrelated processes run unchanged
        return real_popen([sys.executable, "-c", CHILD_SHIM, str(log)], *args, **kwargs)

    with monkeypatch.context() as patch:
        for name in ("connect", "connect_ex"):
            real = getattr(socket.socket, name)

            def wrapper(self, address, *args, _real=real, **kwargs):
                attempts.append(address)
                return _real(self, address, *args, **kwargs)

            patch.setattr(socket.socket, name, wrapper)
        patch.setattr(subprocess, "Popen", popen)
        try:
            yield attempts
        finally:
            for line in log.read_text().splitlines():
                address = json.loads(line)
                attempts.append(tuple(address) if isinstance(address, list) else address)


def non_loopback(attempts):
    return [a for a in attempts if isinstance(a, tuple) and a[0] not in LOOPBACK]


def request_filing(world, filename):
    """A filing request through the real API, with a unique approved destination name."""
    client, h, _, admin, _ = world.scenario
    doc, receipt, path = manual_source(world.scenario, filename)
    response = client.post("/api/v1/filing/request", headers=h, json=body(doc, receipt))
    assert response.status_code == 201, response.text
    identifier = response.json()["filing"]["id"]
    with admin() as db:
        row = db.execute(
            select(
                FilingExecution.id,
                FilingExecution.owner_id,
                FilingExecution.scope_key,
                FilingExecution.document_id,
            ).where(FilingExecution.id == identifier)
        ).one()
    return row, path


def due_reminder(world, monkeypatch, title):
    """A reminder whose time has just passed, made through the real API."""
    client, h, _, _, _ = world.scenario
    task = create_task(client, h, title=title).json()
    response = schedule(client, h, task, identity.now_utc() + timedelta(seconds=1))
    assert response.status_code == 200, response.text
    later(monkeypatch, 2)
    return response.json()


def listed_ids(client, h, state):
    response = client.post(
        "/api/v1/filing/query", headers=h, json={"scope": "household_shared", "state": state}
    )
    assert response.status_code == 200, response.text
    return {item["id"] for item in response.json()["items"]}


def operations_read(client, h, path):
    response = client.post(
        f"/api/v1/operations/{path}", headers=h, json={"scope": "technical_admin"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def answer_events(world):
    with fresh(world.admin) as db:
        return Counter(
            db.scalars(
                select(AuditEvent.event_type).where(
                    AuditEvent.initiator_id == str(world.user),
                    AuditEvent.event_type.like("answers.%"),
                )
            )
        )


def ledger(world, filings, reminders, source):
    """Durable effects, read on a brand-new unpooled connection (nothing a worker's session saw)."""
    with fresh(world.admin) as db:
        return {
            "filed": {
                name: db.scalar(
                    select(func.count())
                    .select_from(FilingExecutionEvent)
                    .where(
                        FilingExecutionEvent.execution_id == row.id,
                        FilingExecutionEvent.operation == "filed",
                    )
                )
                for name, row in filings.items()
            },
            "delivered": {
                name: db.scalar(
                    select(func.count())
                    .select_from(TaskReminderEvent)
                    .where(
                        TaskReminderEvent.reminder_id == UUID(reminder["id"]),
                        TaskReminderEvent.operation == "delivered",
                    )
                )
                for name, reminder in reminders.items()
            },
            "changes": sorted(
                db.scalars(select(CalendarChange.seq).where(CalendarChange.source_id == source))
            ),
        }


def test_gate_8_whole_mvp_outage_and_recovery_in_order(world, monkeypatch, tmp_path):
    client, h, _, admin, _ = world.scenario
    maker, runtime_engine = world.maker, world.runtime_engine
    destination = OutageDestination()

    # ---------------------------------------------------------------- P0: healthy baseline
    # setup() freezes the application clock a moment after the reminder's time.
    _, _, _, _, _, r0 = setup(world.scenario, monkeypatch)
    question = reviewed_unique_source(client, h)
    enabled(monkeypatch)
    with monkeypatch.context() as healthy_model:
        healthy_model.setattr(
            "app.answer_adapter.select_passages",
            lambda *args: {
                "status": "selected",
                "invoked": True,
                "selection": {"status": "insufficient", "passages": []},
            },
        )
        assert ask(client, h, question=question).json()["status"] == "insufficient"
    assert only_pass(runtime_engine, r0) == "delivered"
    row_a, path_a = request_filing(world, f"synthetic-a-{uuid4().hex[:8]}.txt")
    assert filing_worker.process(maker, row_a, destination) == "filed"
    source = private_source(world)
    world.writer.append([series_item()])
    assert world.sync(source)["outcome"] == "ok"
    baseline = ledger(world, {"a": row_a}, {"r0": r0}, source)
    assert baseline == {"filed": {"a": 1}, "delivered": {"r0": 1}, "changes": [1]}
    assert destination.writes == 1 and list(destination.files) == [path_a]

    # ---------------------------------------------------------------- P1: internet disconnected
    # Every external source fails together: the answer service refuses connections, the calendar
    # provider raises, the filing destination is unreachable.
    destination.offline = True
    calls_before_outage = destination.put_calls
    stop_answer_service(monkeypatch)
    events_before = answer_events(world)
    with watched_sockets(monkeypatch, tmp_path) as attempts:
        # Local work stays useful: a manual task is made and read back.
        made = create_task(client, h, title="Synthetic offline task")
        assert made.status_code in {200, 201}, made.text
        listing = query_tasks(client, h, status="all")
        assert listing.status_code == 200 and made.json()["id"] in {
            item["id"] for item in listing.json()["items"]
        }
        # The document answer says unavailable, invents nothing, keeps the excerpt, is audited.
        value = ask(client, h, question=question).json()
        assert value["status"] == "unavailable" and value["passages"] == []
        assert value["model_invoked"] is False and value["execution_allowed"] is False
        assert len(value["sources"]) == 1 and "TOTAL 123.45" in value["sources"][0]["text"]
        # A reminder that falls due is delivered once, with no inference involved.
        r1 = due_reminder(world, monkeypatch, "Synthetic offline reminder")
        assert only_pass(runtime_engine, r1) == "delivered"
        assert only_pass(runtime_engine, r1) == "skipped"
        # The calendar keeps its last-known events and says so; the change made meanwhile waits.
        world.writer.append([series_item("s2", 1)])
        world.clock.advance(seconds=1)
        assert world.sync(source, factory=calendar_offline)["outcome"] == "retry_wait"
        state = world.state(source)
        assert state.last_error_code == "provider_unavailable" and state.applied_seq == 1
        view = briefing(client, h, horizon_days=calendar_codes.BRIEFING_HORIZON_DAYS)
        (entry,) = [c for c in view["calendars"] if c["id"] == str(source)]
        assert entry["source_state"] == "unavailable" and entry["as_of"] is not None
        events = [e for e in view["events"] if e["source_id"] == str(source)]
        assert events and {e["source_state"] for e in events} == {"unavailable"}
        # FINDING F2: the boolean stays false right after a failure (only age turns it true).
        assert entry["stale"] is False
        # New filing work is accepted and queues; the unreachable destination is written once.
        row_b, path_b = request_filing(world, f"synthetic-b-{uuid4().hex[:8]}.txt")
        queued = snap(admin, row_b)
        assert queued["state"] == "pending" and queued["attempts"] == 0
        later(monkeypatch, 200)  # past the observer's grace, with no worker pass yet
        assert observed(admin, "filing", "overdue", row_b.id, FilingExecution.id)
        assert filing_worker.process(maker, row_b, destination) == "unknown"
        for _ in range(filing.MAX_ATTEMPTS + 1):
            due(admin, row_b)
            assert filing_worker.process(maker, row_b, destination) == "unknown"
        held = snap(admin, row_b)
        assert held["state"] == "unknown" and held["reason"] == "ambiguous_outcome"
        assert held["attempts"] == 1
        assert destination.put_calls == calls_before_outage + 1
        assert str(row_b.id) in listed_ids(client, h, "unknown")
    # Control: the recorder saw the adapter reach for the closed loopback port, and nothing else.
    closed_port = int(settings.ollama_url.rsplit(":", 1)[1])
    assert ("127.0.0.1", closed_port) in attempts
    assert non_loopback(attempts) == []  # no cloud fallback was attempted
    delta = answer_events(world) - events_before
    assert set(delta) == {"answers.prepared", "answers.unavailable"}
    assert delta["answers.unavailable"] == 1
    # Pre-outage effects are untouched; the pending ones are still pending.
    pending = {"a": row_a, "b": row_b}
    during = ledger(world, pending, {"r0": r0, "r1": r1}, source)
    assert during == {
        "filed": {"a": 1, "b": 0},
        "delivered": {"r0": 1, "r1": 1},
        "changes": [1],
    }
    assert destination.writes == 1 and list(destination.files) == [path_a]

    # ---------------------------------------------------------------- P2: inference stopped
    # The answer service stays stopped. Deterministic reminders must not depend on it: prove it by
    # making any inference call fail loudly while one is delivered.
    touched = []

    def forbidden(*args):
        touched.append(args)
        raise AssertionError("a reminder must not invoke inference")

    with monkeypatch.context() as no_inference:
        no_inference.setattr("app.answer_adapter.select_passages", forbidden)
        r2 = due_reminder(world, monkeypatch, "Synthetic reminder while inference is stopped")
        assert only_pass(runtime_engine, r2) == "delivered"
        assert only_pass(runtime_engine, r2) == "skipped"
        assert create_task(
            client, h, title="Synthetic manual task, inference stopped"
        ).status_code in {
            200,
            201,
        }
    assert touched == []
    overview = operations_read(client, h, "read")
    states = {item["key"]: item["state"] for item in overview["components"]}
    assert states["api"] == states["database"] == "observed"
    # FINDING F1: configuration is reported; the stopped service is never probed.
    assert states["local_answers"] == "configured_unverified" and states["workers"] == "unknown"
    work = operations_read(client, h, "work-status")
    assert [q["key"] for q in work["queues"]] == list(operations.WORK_QUEUES)
    # FINDING F3: work-status does not observe calendar sync.
    assert "calendar_sync" in work["not_observed"]

    # ---------------------------------------------------------------- P3: capacity exhausted
    # The destination answers but has no space. (B stays as it was: nobody has retried it yet.)
    destination.offline, destination.full = False, True
    row_c, _path_c = request_filing(world, f"synthetic-c-{uuid4().hex[:8]}.txt")
    calls_before_full = destination.put_calls
    outcomes = []
    for _ in range(filing.MAX_ATTEMPTS):
        outcomes.append(filing_worker.process(maker, row_c, destination))  # any raise is ambiguous
        due(admin, row_c)
        outcomes.append(filing_worker.process(maker, row_c, destination))  # lookup says absent
    assert outcomes == ["unknown", "retried", "unknown", "retried", "unknown", "failed"]
    full = snap(admin, row_c)
    # FINDING F4: no paused state and no capacity reason; the end is the generic exhausted one.
    assert full["state"] == "failed" and full["reason"] == "attempts_exhausted"
    assert destination.put_calls == calls_before_full + filing.MAX_ATTEMPTS
    assert list(destination.files) == [path_a]
    assert str(row_c.id) in listed_ids(client, h, "failed")
    paused = client.post(
        "/api/v1/filing/query", headers=h, json={"scope": "household_shared", "state": "paused"}
    )
    assert paused.status_code == 422  # "paused" is not a filing state the API knows
    # FINDING F6: a failed filing is in no operations queue.
    for kind in ("overdue", "stalled"):
        assert not observed(admin, "filing", kind, row_c.id, FilingExecution.id)
    # FINDING F7: capacity is never measured.
    overview = operations_read(client, h, "read")
    assert {i["key"]: i["state"] for i in overview["components"]}["storage_capacity"] == "unknown"
    assert snap(admin, row_b)["state"] == "unknown"

    # ---------------------------------------------------------------- P4: everything restored
    destination.full = False
    monkeypatch.setattr(
        "app.answer_adapter.select_passages",
        lambda *args: {
            "status": "selected",
            "invoked": True,
            "selection": {"status": "insufficient", "passages": []},
        },
    )
    assert ask(client, h, question=question).json()["status"] == "insufficient"
    due(admin, row_b)
    assert filing_worker.process(maker, row_b, destination) == "retried"
    assert filing_worker.process(maker, row_b, destination) == "filed"
    world.clock.advance(seconds=calendar_codes.BACKOFF_SECONDS[0] + 1)
    recovered = world.sync(source)  # automatic: not an explicit owner request
    assert (recovered["outcome"], recovered["changes"]) == ("ok", 1)
    # FINDING F5: the capacity-failed filing does not resume when space returns.
    later(monkeypatch, 200)
    assert filing_worker.process(maker, row_c, destination) == "skipped"
    assert snap(admin, row_c)["state"] == "failed"

    restored = ledger(world, {**pending, "c": row_c}, {"r0": r0, "r1": r1, "r2": r2}, source)
    assert restored == {
        "filed": {"a": 1, "b": 1, "c": 0},
        "delivered": {"r0": 1, "r1": 1, "r2": 1},
        "changes": [1, 2],
    }
    assert destination.writes == 2 and sorted(destination.files) == sorted([path_a, path_b])

    # A second round of every pass changes nothing, durably.
    puts_after_restore = destination.put_calls
    for row in (row_a, row_b, row_c):
        assert filing_worker.process(maker, row, destination) == "skipped"
    for reminder in (r0, r1, r2):
        assert only_pass(runtime_engine, reminder) == "skipped"
    world.clock.advance(seconds=1)
    assert world.sync(source)["changes"] == 0
    assert destination.put_calls == puts_after_restore and destination.writes == 2
    again = ledger(world, {**pending, "c": row_c}, {"r0": r0, "r1": r1, "r2": r2}, source)
    assert again == restored
    with fresh(world.admin) as db:
        assert db.get(FilingExecution, row_a.id).state == "filed"
        assert db.get(FilingExecution, row_b.id).state == "filed"
        assert db.get(FilingExecution, row_c.id).state == "failed"
        for reminder in (r0, r1, r2):
            assert db.get(TaskReminder, UUID(reminder["id"])).state == "delivered"
        assert db.get(CalendarSyncState, source).status == "ok"
