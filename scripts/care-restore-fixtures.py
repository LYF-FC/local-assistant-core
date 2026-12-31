"""Synthetic childcare rows for the isolated logical recovery test: a journal, a dose, a food decision, a medicine plan
with two versions and two reminder marks (spec 140). ``check`` runs on the restored copy only."""

import sys
from datetime import UTC, date, datetime
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from app import (
    care_captures,
    care_erasure,
    care_journal,
    care_medicines,
    care_model,
    care_reminders,
    identity,
)
from app.care_types import NoteRequest
from app.config import settings
from app.db import SessionLocal
from app.manage import set_scope
from app.models import (
    CareCapture,
    CareCaptureKey,
    CareConfirmationReceipt,
    CareEntry,
    CareEntryRevision,
    CareFoodDecision,
    CareJournal,
    CareJournalMember,
    CareMedicinePlan,
    CareReminderMark,
    User,
)

assert settings.env == "test" and settings.postgres_db in {
    "butler_test",
    "butler_test_restore",
}
assert settings.postgres_user == "postgres"
phase = sys.argv[1]
assert phase in {"seed", "check", "export", "gone"}


def key(name: str):
    return uuid5(NAMESPACE_URL, "butler-synthetic-care-restore-" + name)


JOURNAL, PARENT, DOSE, PLAN = key("journal"), key("parent"), key("dose"), key("plan")
FIRST, SECOND = (
    datetime(2026, 1, 1, 8, tzinfo=UTC),
    datetime(2026, 1, 3, 12, tzinfo=UTC),
)
GIVEN = datetime(2026, 1, 3, 8, 5, tzinfo=UTC)
INSTRUCTION = {"source": "leaflet", "min_interval_min": 360}
PHONE_KEY = "bcap_" + "A" * 43  # synthetic, like everything here
CONTENTS = [
    {
        "kind": "medicine",
        "name": name,
        "amount": amount,
        "unit": "ml",
        "when": "times",
        "times": ["08:00", "20:00"],
        "starts_on": "2026-01-01",
        "instruction": INSTRUCTION,
    }
    for name, amount in (("synthetic-syrup", "2.5"), ("synthetic-drops", "4"))
]
VALUES = {
    "kind": "medicine",
    "name": "synthetic-syrup",
    "plan": str(PLAN),
    "slot": "2026-01-03 08:00",
}

if (
    phase == "export"
):  # the complete file, as a parent would have downloaded it (spec 142)
    with SessionLocal() as db:
        document, _ = care_journal.export_document(db, db.get(CareJournal, JOURNAL))
    sys.stdout.buffer.write(care_journal.export_bytes(document))
    raise SystemExit(0)

with SessionLocal.begin() as db:
    if phase == "gone":
        assert db.get(CareJournal, JOURNAL) is None
        for model in care_erasure.OWNED:
            found = (
                select(func.count())
                .select_from(model)
                .where(model.journal_id == JOURNAL)
            )
            assert db.scalar(found) == 0, model.__tablename__
    elif phase == "seed":
        parent = User(
            id=PARENT,
            slug="synthetic-care-restore",
            display_name="Synthetic",
            is_active=True,
            created_at=FIRST,
            updated_at=FIRST,
        )
        db.add(parent)
        db.flush()
        set_scope(db, parent, "parents_child", True)
        db.add(
            CareJournal(
                id=JOURNAL, subject_id=key("child"), timezone="UTC", created_at=FIRST
            )
        )
        db.flush()
        db.add(
            CareJournalMember(
                journal_id=JOURNAL, user_id=PARENT, active=True, granted_at=FIRST
            )
        )
        db.flush()
        when = {
            "occurrence_precision": "exact",
            "occurred_at": GIVEN,
            "occurred_on": None,
        }
        db.add(
            CareEntry(
                journal_id=JOURNAL,
                entry_id=DOSE,
                entry_type="medicine",
                actor_id=PARENT,
                confirmed_at=GIVEN,
                current_revision=1,
                **when,
            )
        )
        db.flush()
        db.add(
            CareEntryRevision(
                journal_id=JOURNAL,
                entry_id=DOSE,
                revision=1,
                actor_id=PARENT,
                revised_at=GIVEN,
                source="typed_entry",
                occurrence_source="explicit",
                snapshot={"type": "medicine", "values": VALUES},
                **when,
            )
        )
        db.flush()
        db.add(
            CareConfirmationReceipt(
                journal_id=JOURNAL,
                parent_id=PARENT,
                submission_key="synthetic-care-restore",
                payload_digest="a" * 64,
                entry_ids=[str(DOSE)],
                confirmed_at=GIVEN,
            )
        )
        db.add(
            CareFoodDecision(
                journal_id=JOURNAL,
                number=1,
                food_name="synthetic-pear",
                action="excluded",
                parent_id=PARENT,
                decided_at=GIVEN,
            )
        )
        for revision, (content, written) in enumerate(
            zip(CONTENTS, (FIRST, SECOND), strict=True), 1
        ):
            db.add(
                CareMedicinePlan(
                    journal_id=JOURNAL,
                    plan_id=PLAN,
                    revision=revision,
                    state="active",
                    content=content,
                    parent_id=PARENT,
                    written_at=written,
                )
            )
        for number, action in enumerate(("cleared", "restored"), 1):
            db.add(
                CareReminderMark(
                    journal_id=JOURNAL,
                    number=number,
                    subject="plan",
                    subject_id=PLAN,
                    day=date(2026, 1, 2),
                    slot="20:00",
                    action=action,
                    parent_id=PARENT,
                    marked_at=SECOND,
                )
            )
        # Spec 148 step B: a key made with this database, one that waits and one that was checked.
        db.add(
            CareCaptureKey(
                journal_id=JOURNAL,
                key_id=key("capture-key"),
                parent_id=PARENT,
                label="Synthetic phone",
                secret_sha256=identity.digest(PHONE_KEY),
                stamp=care_model.database_stamp(db),
                created_at=FIRST,
            )
        )
        db.flush()
        for name, words, state in (
            ("note", "synthetic-note", "open"),
            ("checked", None, "saved"),
        ):
            db.add(
                CareCapture(
                    journal_id=JOURNAL,
                    capture_id=key(name),
                    key_id=key("capture-key"),
                    said_at=GIVEN,
                    text=words,
                    state=state,
                    closed_at=None if state == "open" else SECOND,
                )
            )
    else:
        assert settings.postgres_db == "butler_test_restore"
        # The text that waited is there. The phone's key no longer works in the restored database.
        assert [n["text"] for n in care_captures.export_rows(db, JOURNAL)] == [
            "synthetic-note"
        ]
        phone = db.get(CareCaptureKey, (JOURNAL, key("capture-key")))
        assert phone.ended_at is None and phone.stamp != care_model.database_stamp(db)
        assert (
            care_captures.add(db, f"Bearer {PHONE_KEY}", NoteRequest(text="x")).status
            == 401
        )
        plan = care_reminders.load_plans(db, JOURNAL)[str(PLAN)]
        assert [v.content for v in plan.versions] == CONTENTS
        assert [v.written_at for v in plan.versions] == [FIRST, SECOND]
        assert [v.parent_id for v in plan.versions] == [PARENT, PARENT]
        marks = db.scalars(
            select(CareReminderMark)
            .where(CareReminderMark.journal_id == JOURNAL)
            .order_by(CareReminderMark.number)
        ).all()
        assert [(m.number, m.action, m.slot, m.subject_id) for m in marks] == [
            (1, "cleared", "20:00", PLAN),
            (2, "restored", "20:00", PLAN),
        ]
        food = db.scalars(
            select(CareFoodDecision).where(CareFoodDecision.journal_id == JOURNAL)
        ).one()
        assert (food.food_name, food.action) == ("synthetic-pear", "excluded")
        head, rev = (
            db.get(CareEntry, (JOURNAL, DOSE)),
            db.get(CareEntryRevision, (JOURNAL, DOSE, 1)),
        )
        assert head.current_revision == 1 and rev.snapshot["values"] == VALUES
        assert db.get(CareJournalMember, (JOURNAL, PARENT)).active is True
        # What the restored rows mean is unchanged: the dose answers the reminder of the product named then.
        zone = ZoneInfo("UTC")
        slots = care_medicines.slots_of(plan, date(2026, 1, 3), zone)
        care_medicines.link_doses(slots, [care_reminders.dose_of(head, rev)], zone)
        assert [(s.label, s.version.revision, s.doses) for s in slots] == [
            ("08:00", 1, [str(DOSE)]),
            ("20:00", 2, []),
        ]
        # The two tables stay append-only for the application after a restore.
        for table in ("care_medicine_plans", "care_reminder_marks"):
            assert db.scalar(select(func.count()).select_from(text(table))) >= 2
            rights = [
                db.scalar(
                    text("SELECT has_table_privilege('butler_runtime', :t, :r)"),
                    {"t": table, "r": right},
                )
                for right in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
            ]
            assert rights == [True, True, False, False, False]
print(f"Synthetic childcare recovery {phase} completed")
