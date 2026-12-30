"""Spec 142: the operator's full erase and the record against older backups, on SQLite (synthetic data only).

The table-owning connection, the lock, the compaction and a real older dump need PostgreSQL: see
``integration/test_care_erasure_postgres.py`` and ``scripts/test-db-restore.sh``.
"""

# ruff: noqa: F811  (the ``world`` and ``clock`` fixtures are imported from test_care_journal)
import io
import json
import uuid

import pytest
from sqlalchemy import func, select
from test_care_export import export_world
from test_care_journal import clock, confirm, world  # noqa: F401

from app import care_erasure as erasure
from app import identity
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
    assert ours == erasure.TABLES and len(ours) == 8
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
        (event,) = db.scalars(select(AuditEvent).where(AuditEvent.event_type == erasure.ERASED))
    assert event.entity_id == main and event.after_json["care_entries"] == 4
    trail = json.dumps(event.after_json) + said + record.read_text()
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
    assert code == 3 and "Run reconcile first" in said and str(main) not in said
    assert cli("reconcile")[0] == 0
    assert set(rows_of(world, str(main)).values()) == {0} and cli("check")[0] == 0
    code, said = cli("reconcile")
    assert code == 0 and "Nothing to erase again" in said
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
