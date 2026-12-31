"""Spec 143 on a disposable PostgreSQL 17: the stamp that ends a model choice when the database is restored."""

import pytest
from sqlalchemy import text

from app.care_model import database_stamp

pytestmark = pytest.mark.integration


def test_the_stamp_is_steady_and_the_runtime_role_can_read_it(fresh_database):
    one = fresh_database()
    with one.runtime() as db:
        first = database_stamp(db)
    with one.runtime() as db:
        assert database_stamp(db) == first
    with one.owner() as db:
        assert database_stamp(db) == first


def test_another_database_or_reloaded_tables_have_another_stamp(fresh_database):
    one, two = fresh_database(), fresh_database()
    with one.owner() as db, two.owner() as other:
        first = database_stamp(db)
        assert database_stamp(other) != first
        # What a restore into the same database does to a table: it is emptied and filled again, or made again.
        # The audit table refuses that by itself.
        db.execute(text("TRUNCATE care_journals CASCADE"))
        assert database_stamp(db) != first
        db.rollback()
        assert database_stamp(db) == first
