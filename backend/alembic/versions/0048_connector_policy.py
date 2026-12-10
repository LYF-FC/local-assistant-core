"""Spec 102: deny-by-default permissions by person, connector and action class.

``connector_policies`` holds identifiers and a closed action class only. No row, or a revoked row,
means deny; the table starts empty. The runtime role is granted SELECT, INSERT and UPDATE by role
configuration; revocation is an update, and it gets no DELETE and no TRUNCATE. Downgrade drops the
table and so forgets every grant, which leaves every external connector denied.
"""

from alembic import op

revision = "0048_connector_policy"
down_revision = "0047_needs_candidate_states"
branch_labels = None
depends_on = None

TABLE = """
CREATE TABLE public.connector_policies (
  id uuid PRIMARY KEY,
  person_id uuid NOT NULL REFERENCES public.users (id),
  connector varchar(64) NOT NULL,
  action_class varchar(16) NOT NULL,
  granted_at timestamptz NOT NULL,
  revoked_at timestamptz,
  CONSTRAINT uq_connector_policy UNIQUE (person_id, connector, action_class),
  CONSTRAINT ck_connector_policy_name CHECK (connector ~ '^[a-z][a-z0-9_.-]{0,63}$'),
  CONSTRAINT ck_connector_policy_class CHECK (
    action_class IN ('read','propose','write','external_send'))
);
REVOKE ALL ON TABLE public.connector_policies FROM PUBLIC;
"""


def upgrade():
    op.execute(TABLE)


def downgrade():
    op.execute("DROP TABLE public.connector_policies")
