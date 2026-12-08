"""Spec 094: a routine may name another household member as the assignee of its future tasks.

Recipient eligibility is checked by the application, as for 0042's task assignee. The routine
seals already allow this column: a delegation is an ordinary counted change with its own revision.

Downgrade drops the column. Tasks already generated keep their assignee until 0042 is downgraded.

Revision ID: 0043_routine_delegation
Revises: 0042_task_delegation
"""

import sqlalchemy as sa

from alembic import op

revision = "0043_routine_delegation"
down_revision = "0042_task_delegation"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("routines", sa.Column("delegate_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("routines_delegate_id_fkey", "routines", "users", ["delegate_id"], ["id"])


def downgrade():
    op.drop_column("routines", "delegate_id")
