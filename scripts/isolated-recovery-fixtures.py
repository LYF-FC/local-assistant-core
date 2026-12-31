"""Synthetic rows for the isolated production-class recovery drill (disposable server only)."""

import json
import sys
from uuid import UUID

import psycopg
from app import identity
from app.config import settings
from app.db import SessionLocal
from app.manage import provision

if settings.env != "production" or not settings.postgres_db.startswith("butler_restore_"):
    raise RuntimeError("These fixtures belong to the disposable isolated recovery drill only")
phase = sys.argv[1] if len(sys.argv) == 2 else ""
assert phase in {"seed", "state"}
url = settings.database_url.replace("postgresql+psycopg", "postgresql", 1)
approval = UUID("e1000000-2222-4222-8222-222222222221")
consumed = UUID("e1000000-2222-4222-8222-222222222222")
job = UUID("e2000000-2222-4222-8222-222222222222")
outbox = UUID("e3000000-2222-4222-8222-222222222222")
session = UUID("f3000000-2222-4222-8222-222222222222")
PASSWORD = "synthetic-isolated-drill-password-only-0123456789"
NOTE = '{"note":"synthetic-isolated-drill-only"}'
if phase == "seed":
    with SessionLocal.begin() as db:
        operator = provision(
            db, "isolated-drill-admin", "Synthetic recovery administrator", PASSWORD, {"technical_admin"}
        ).id
        member = provision(
            db, "isolated-drill-member", "Synthetic restored member", PASSWORD, {"household_shared"}
        ).id
    with psycopg.connect(url) as db:
        db.execute(
            "INSERT INTO public.auth_sessions(id,user_id,token_hash,csrf_hash,created_at,last_seen_at,expires_at) VALUES(%s,%s,%s,%s,clock_timestamp()-interval '2 hours',clock_timestamp(),clock_timestamp()+interval '1 hour')",
            (
                session,
                member,
                identity.digest("synthetic-isolated-drill-session-" + "a" * 48),
                identity.digest("synthetic-isolated-drill-csrf"),
            ),
        )
        for n in (approval, consumed):
            db.execute(
                "INSERT INTO public.approvals(id,scope_key,action_type,status,requested_by,request_payload,payload_hash,policy_version,requested_at,expires_at) VALUES(%s,'household_shared','validation.noop','pending',%s,%s,repeat('b',64),'v0.1-record-only-1',clock_timestamp(),clock_timestamp()+interval '1 hour')",
                (n, str(operator), NOTE),
            )
        db.execute(
            "UPDATE public.approvals SET status='approved',approved_by=%s,resolved_at=clock_timestamp() WHERE id=%s",
            (operator, consumed),
        )
        db.execute(
            "UPDATE public.approvals SET status='consumed',consumed_at=clock_timestamp() WHERE id=%s",
            (consumed,),
        )
        db.execute(
            "INSERT INTO public.durable_jobs(id,approval_id,requested_by,scope_key,action_type,payload_hash,idempotency_hash,status,created_at) VALUES(%s,%s,%s,'household_shared','validation.noop',repeat('b',64),repeat('7',64),'queued',clock_timestamp())",
            (job, consumed, operator),
        )
        db.execute(
            "INSERT INTO public.job_outbox(id,job_id,state,attempts,available_at) VALUES(%s,%s,'pending',0,clock_timestamp())",
            (outbox, job),
        )
    print(json.dumps({"operator": str(operator), "approval": str(approval), "job": str(job)}))
else:
    with psycopg.connect(url) as db:

        def one(query, *args):
            return db.execute(query, args).fetchone()[0]

        print(
            json.dumps(
                {
                    "unrevoked": one(
                        "SELECT count(*) FROM public.auth_sessions WHERE revoked_at IS NULL"
                    ),
                    "session_audits": one(
                        "SELECT count(*) FROM public.audit_events WHERE event_type='admin.restored_sessions_revoked'"
                    ),
                    "execution_audits": one(
                        "SELECT count(*) FROM public.audit_events WHERE event_type='admin.restored_execution_quarantined'"
                    ),
                    "approval": one("SELECT status FROM public.approvals WHERE id=%s", approval),
                    "job": one("SELECT status FROM public.durable_jobs WHERE id=%s", job),
                    "outbox": one("SELECT state FROM public.job_outbox WHERE id=%s", outbox),
                }
            )
        )
