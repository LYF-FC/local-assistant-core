"""Spec 142: the operator's full erase and the record against older backups, on SQLite (synthetic data only).

The table-owning connection, the lock, the compaction and a real older dump need PostgreSQL: see
``integration/test_care_erasure_postgres.py`` and ``scripts/test-db-restore.sh``.
"""

# ruff: noqa: F811  (the ``world`` and ``clock`` fixtures are imported from test_care_journal)
import io
import json
import os
import uuid
from pathlib import Path

import pytest
import yaml
from sqlalchemy import event, func, select
from test_care_export import export_world
from test_care_journal import clock, confirm, world  # noqa: F401

from app import care_erasure as erasure
from app import erasure_gate, identity
from app.config import settings
from app.models import AuditEvent, Base, CareEntry, CareJournal

A, B = uuid.uuid4(), uuid.uuid4()


@pytest.fixture
def record(tmp_path):
    path = tmp_path / "erased-journals.jsonl"
    erasure.create_record(path)
    return path


# --- the record ---


def test_the_record_keeps_each_journal_once_and_nothing_else(record):
    at = identity.now_utc()
    erasure.add_to_record(record, A, at)
    before = record.read_bytes()
    erasure.add_to_record(record, A, at)
    assert record.read_bytes() == before
    erasure.add_to_record(record, B, at)
    assert set(erasure.read_record(record)) == {A, B}
    rows = [json.loads(line) for line in record.read_text().splitlines()]
    assert rows[0] == erasure.HEADER
    assert all(set(row) == {"journal_id", "erased_at"} for row in rows[1:])


def test_an_existing_record_is_never_replaced(record):
    erasure.add_to_record(record, A, identity.now_utc())
    with pytest.raises(erasure.Refused, match="never replaced"):
        erasure.create_record(record)
    assert set(erasure.read_record(record)) == {A}


@pytest.mark.parametrize(
    "content",
    [
        "",
        "{}\n",
        '{"format": "butler-care-erasures", "version": 2}\n',
        json.dumps(erasure.HEADER) + "\nnot json\n",
        json.dumps(erasure.HEADER)
        + '\n{"journal_id": "x", "erased_at": "2026-12-30T10:00:00+00:00"}\n',
        json.dumps(erasure.HEADER) + f'\n{{"journal_id": "{A}", "erased_at": "yesterday"}}\n',
        json.dumps(erasure.HEADER) + f'\n{{"journal_id": "{A}"}}\n',
        json.dumps(erasure.HEADER) + "\n[]\n",
        json.dumps(erasure.HEADER) + f'\n{{"journal_id": "{A}", "erased_at"',
    ],
)
def test_a_damaged_or_missing_record_never_reads_as_empty(tmp_path, content):
    path = tmp_path / "record.jsonl"
    with pytest.raises(erasure.Refused, match="missing"):
        erasure.read_record(path)
    path.write_text(content)
    with pytest.raises(erasure.Refused, match="damaged"):
        erasure.read_record(path)


def test_every_childcare_table_is_known():
    """A new table has to be added to the command, or the erase refuses."""
    ours = {name for name in Base.metadata.tables if name.startswith("care_")}
    assert ours == erasure.TABLES and len(ours) == 10
    others = {
        table.name
        for table in Base.metadata.tables.values()
        if table.name not in ours and "journal_id" in table.columns
    }
    assert others == set()


# --- the erase ---


@pytest.fixture
def cli(world, record, monkeypatch, capsys):
    monkeypatch.setattr(erasure, "SessionLocal", world.store)
    monkeypatch.setattr(settings, "env", "test")

    def run(action, *argv, export=b"", path=record):
        class Standard:
            buffer = io.BytesIO(export)

        monkeypatch.setattr("sys.stdin", Standard)
        capsys.readouterr()
        base = ["--environment", "test", action, "--record", str(path)]
        code = erasure.main([*base, *argv])
        out = capsys.readouterr()
        return code, out.out + out.err

    return run


def ids(journal):
    return ("--journal-id", journal, "--confirm", journal)


def exported(actor, world):
    response = actor.post("/export", {"journal_id": world.ids["main"]})
    assert response.status_code == 200
    return response.content


def rows_of(world, journal):
    with world.store() as db:
        return {
            model.__tablename__: db.scalar(
                select(func.count())
                .select_from(model)
                .where(model.journal_id == uuid.UUID(journal))
            )
            for model in erasure.OWNED
        }


def test_the_complete_file_is_asked_for_and_then_every_row_goes(world, cli, record):
    export_world(world)
    a, main = world.actor("parent-a"), world.ids["main"]
    old = exported(a, world)
    late = confirm(a, world, [{"type": "sleep", "values": {"phase": "slept"}}])
    assert late.status_code == 201
    for wrong in (old, b"{}", exported(a, world)[:-1]):
        code, said = cli("erase", *ids(main), export=wrong)
        assert code == 2 and "Nothing was erased" in said
    assert erasure.read_record(record) == {} and rows_of(world, main)["care_entries"] == 4

    code, said = cli("erase", *ids(main), export=exported(a, world))
    assert code == 0 and "Older backups still hold the journal" in said
    assert set(rows_of(world, main).values()) == {0}
    assert set(erasure.read_record(record)) == {uuid.UUID(main)}
    with world.store() as db:
        assert db.get(CareJournal, uuid.UUID(main)) is None
        (audit,) = db.scalars(select(AuditEvent).where(AuditEvent.event_type == erasure.ERASED))
    assert audit.entity_id == main and audit.after_json["care_entries"] == 4
    trail = json.dumps(audit.after_json) + said + record.read_text()
    assert "synthetic-" not in trail
    # A parent who is still signed in finds nothing, and cannot write into it.
    assert a.post("/timeline", {"journal_id": main}).status_code == 403
    assert confirm(a, world, [{"type": "diaper", "values": {"kind": "wet"}}]).status_code == 403
    assert cli("check")[0] == 0
    code, said = cli("erase", *ids(main), export=b"{}")
    assert code == 2 and "already erased" in said


def test_another_journal_is_not_touched(world, cli):
    export_world(world)
    with world.store() as db:
        others = [str(i) for i in db.scalars(select(CareJournal.id)) if str(i) != world.ids["main"]]
    before = {i: rows_of(world, i) for i in others}
    assert others and any(v["care_journal_members"] for v in before.values())
    a = world.actor("parent-a")
    assert cli("erase", *ids(world.ids["main"]), export=exported(a, world))[0] == 0
    assert {i: rows_of(world, i) for i in others} == before


def test_nothing_is_erased_when_the_record_cannot_be_used(world, cli, record, tmp_path):
    export_world(world)
    a, main = world.actor("parent-a"), world.ids["main"]
    before = rows_of(world, main)
    file = exported(a, world)
    assert cli("erase", *ids(main), export=file, path=tmp_path / "absent.jsonl")[0] == 2
    record.write_text("damaged")
    assert cli("erase", *ids(main), export=file)[0] == 2
    assert rows_of(world, main) == before


def test_a_failure_after_the_record_leaves_a_journal_that_check_reports(
    world, record, monkeypatch, cli
):
    export_world(world)
    a, main = world.actor("parent-a"), world.ids["main"]
    file = exported(a, world)

    def fails(*args):
        raise RuntimeError("synthetic failure")

    with pytest.raises(RuntimeError), world.store.begin() as db:
        erasure.erase(db, uuid.UUID(main), file, record)
        fails()
    assert rows_of(world, main)["care_entries"] == 3
    code, said = cli("check")
    assert code == 3 and "must not start" in said
    assert cli("erase", *ids(main), export=file)[0] == 0 and cli("check")[0] == 0


def test_a_journal_an_older_backup_brought_back_is_found_and_erased_again(world, cli, record):
    export_world(world)
    main = uuid.UUID(world.ids["main"])
    erasure.add_to_record(record, main, identity.now_utc())
    code, said = cli("check")
    assert code == 3 and "then run reconcile" in said and str(main) not in said
    assert cli("reconcile")[0] == 0
    assert set(rows_of(world, str(main)).values()) == {0} and cli("check")[0] == 0
    code, said = cli("reconcile")
    assert code == 0 and "Nothing to erase again" in said and "Keep Butler stopped" in said
    with world.store() as db:
        assert db.scalar(select(func.count()).select_from(CareEntry)) == 0
        events = db.scalars(select(AuditEvent.event_type).where(AuditEvent.entity_id == str(main)))
        assert list(events).count(erasure.AGAIN) == 1


def test_an_old_copy_of_the_record_is_refused(world, cli, record, tmp_path):
    export_world(world)
    stale = tmp_path / "stale.jsonl"
    stale.write_bytes(record.read_bytes())
    a = world.actor("parent-a")
    assert cli("erase", *ids(world.ids["main"]), export=exported(a, world))[0] == 0
    for action in ("check", "reconcile"):
        code, said = cli(action, path=stale)
        assert code == 2 and "use the newest" in said


def test_a_repeated_erase_also_keeps_an_old_copy_of_the_record_out(world, cli, record, tmp_path):
    """The restored backup is older than the erase: only the repeated erase is in its audit trail."""
    export_world(world)
    main = uuid.UUID(world.ids["main"])
    stale = tmp_path / "stale.jsonl"
    stale.write_bytes(record.read_bytes())
    erasure.add_to_record(record, main, identity.now_utc())
    assert cli("reconcile")[0] == 0
    with world.store() as db:
        kinds = set(db.scalars(select(AuditEvent.event_type)))
    assert erasure.AGAIN in kinds and erasure.ERASED not in kinds
    for action in ("check", "reconcile"):
        code, said = cli(action, path=stale)
        assert code == 2 and "use the newest" in said
    # Another journal is not erased into an old copy either.
    before = stale.read_bytes()
    code, said = cli("erase", *ids(str(uuid.uuid4())), export=b"{}", path=stale)
    assert code == 2 and "use the newest" in said and stale.read_bytes() == before
    assert cli("check")[0] == 0


# --- the disk ---


@pytest.fixture
def disk(monkeypatch, world):
    """What happened in which order. While ``broken``, the disk never confirms."""

    class Disk:
        broken = False
        events: list[str]

    def fsync(handle):
        if Disk.broken:
            Disk.events.append("failed")
            raise OSError("synthetic disk failure")
        Disk.events.append("stored")

    def deleted(connection, cursor, statement, *_):
        if statement.startswith("DELETE FROM care_entries"):
            Disk.events.append("deleted")

    Disk.events = []
    monkeypatch.setattr(os, "fsync", fsync)
    with world.store() as db:
        bind = db.get_bind()
    event.listen(bind, "before_cursor_execute", deleted)
    event.listen(world.store, "after_commit", lambda session: Disk.events.append("committed"))
    return Disk


def test_a_retry_waits_for_the_disk_again_before_it_erases(world, cli, record, disk):
    """The first attempt wrote its line, but the disk never confirmed it."""
    export_world(world)
    a, main = world.actor("parent-a"), world.ids["main"]
    file, before = exported(a, world), rows_of(world, main)
    disk.broken = True
    for _ in range(2):  # the second time the line is already there
        code, said = cli("erase", *ids(main), export=file)
        assert code == 2 and "nothing was erased" in said
        assert rows_of(world, main) == before
        assert set(erasure.read_record(record)) == {uuid.UUID(main)}
    disk.broken = False
    disk.events.clear()
    assert cli("erase", *ids(main), export=file)[0] == 0
    # The file and its folder are stored between the deletion and the commit that makes it final.
    after = disk.events[disk.events.index("deleted") :]
    assert after[:4] == ["deleted", "stored", "stored", "committed"]
    assert record.read_text().count(main) == 1


def test_the_line_is_written_again_not_only_waited_for(record, monkeypatch):
    erasure.add_to_record(record, A, identity.now_utc())
    content, written = record.read_text(), []
    real = open

    def watched(*args, **kwargs):
        file = real(*args, **kwargs)
        write = file.write
        file.write = lambda data: (written.append(data), write(data))[1]
        return file

    monkeypatch.setattr(erasure, "open", watched, raising=False)
    erasure.add_to_record(record, A, identity.now_utc())
    erasure.store_record(record)
    assert written == [content, content] and record.read_text() == content


def test_an_erase_is_not_repeated_on_a_record_the_disk_did_not_confirm(world, cli, record, disk):
    export_world(world)
    main = world.ids["main"]
    erasure.add_to_record(record, uuid.UUID(main), identity.now_utc())
    before = rows_of(world, main)
    disk.broken = True
    code, said = cli("reconcile")
    assert code == 2 and "nothing was erased" in said and rows_of(world, main) == before
    disk.broken = False
    disk.events.clear()
    assert cli("reconcile")[0] == 0
    assert disk.events.index("stored") < disk.events.index("deleted")


# --- the check at each start of the API ---


class Stopped(Exception):
    """Stands for the closed container, which never returns."""


@pytest.mark.parametrize(
    ("codes", "started", "waits"),
    [
        ([0], True, 0),
        ([4, 4, 0], True, 2),  # the database came up later
        ([2], False, 0),
        ([3, 0], False, 0),  # the reason goes away: this process does not ask again
        ([4, 3, 0], False, 1),
    ],
)
def test_the_api_starts_only_after_a_clean_check(monkeypatch, record, codes, started, waits):
    left, runs, slept, asked = list(codes), [], [], []

    def answer(path, trail):
        asked.append((path, trail))
        return left.pop(0), "synthetic reason"

    def closed():
        raise Stopped

    def becomes(*command):
        runs.append(command)
        raise Stopped

    monkeypatch.setattr(erasure, "check", answer)
    monkeypatch.setattr(erasure_gate.signal, "signal", lambda *_: None)
    monkeypatch.setattr(erasure_gate.signal, "pause", closed)
    monkeypatch.setattr(erasure_gate.time, "sleep", slept.append)
    monkeypatch.setattr(erasure_gate.os, "execvp", becomes)
    with pytest.raises(Stopped):
        erasure_gate.main([str(record), "uvicorn", "app.main:app"])
    assert runs == ([("uvicorn", ["uvicorn", "app.main:app"])] if started else [])
    assert len(slept) == waits
    assert set(asked) == {
        (record, False)
    }  # never the audit trail, which the API's role cannot read


def test_a_new_start_after_a_repair_opens_so_the_refusal_says_to_stop_first(
    monkeypatch, record, capsys
):
    """The refusal is no lock. The order "stop, repair, other recovery steps, start" is what protects a restore."""
    runs = []

    def closed():
        raise Stopped

    def becomes(*command):
        runs.append(command)
        raise Stopped

    monkeypatch.setattr(erasure_gate.signal, "signal", lambda *_: None)
    monkeypatch.setattr(erasure_gate.signal, "pause", closed)
    monkeypatch.setattr(erasure_gate.os, "execvp", becomes)
    for code, opened in ((3, 0), (0, 1)):  # before the repair, then a restart after it
        monkeypatch.setattr(erasure, "check", lambda path, trail, code=code: (code, "synthetic"))
        with pytest.raises(Stopped):
            erasure_gate.main([str(record), "uvicorn"])
        assert len(runs) == opened
        if not opened:
            assert "Stop Butler before you repair anything" in capsys.readouterr().err


def test_every_start_of_the_api_container_checks_and_gets_no_new_access():
    """The entrypoint is what Docker runs when it starts a container again without Compose."""
    core = Path(__file__).resolve().parents[2] / "infra/core"
    services = yaml.safe_load((core / "erasure-guard.override.yml").read_text())["services"]
    assert set(services) == {"api"} and set(services["api"]) == {"entrypoint", "volumes"}
    assert services["api"]["entrypoint"][:3] == ["python", "-m", "app.erasure_gate"]
    (mount,) = services["api"]["volumes"]
    assert mount["read_only"] is True and mount["target"] == "/erasures"
    for other in core.glob("*.yml"):  # another file could replace it
        if other.name != "erasure-guard.override.yml":
            assert "entrypoint" not in other.read_text(), other.name


@pytest.mark.parametrize(
    "argv",
    [
        ["erase"],
        ["erase", "--journal-id", str(A)],
        ["erase", "--journal-id", str(A), "--confirm", str(B)],
        ["check", "--journal-id", str(A)],
        ["check", "--database", "x"],
        ["wipe"],
    ],
)
def test_the_command_refuses_unclear_arguments(cli, argv):
    with pytest.raises(SystemExit) as stopped:
        cli(*argv)
    assert stopped.value.code == 2


def test_the_command_refuses_another_environment(monkeypatch, record):
    monkeypatch.setattr(settings, "env", "family_alpha")
    with pytest.raises(SystemExit):
        erasure.main(["--environment", "test", "check", "--record", str(record)])
    monkeypatch.setattr(settings, "postgres_db", "synthetic_family")
    with pytest.raises(SystemExit):
        erasure.main(
            [
                "--environment",
                "family_alpha",
                "--database",
                "other",
                "check",
                "--record",
                str(record),
            ]
        )
