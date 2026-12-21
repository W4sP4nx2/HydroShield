"""Postgres transactions shared by replicas and the separate worker processes."""
from contextlib import contextmanager
import os

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from hydroshield.roles import tenant


@contextmanager
def transaction():
    settings = conninfo_to_dict(os.environ["DATABASE_URL"])
    if settings.get("host") not in {"localhost", "127.0.0.1", "::1"}:
        settings["sslmode"] = "verify-full"
    settings.update(connect_timeout=3, prepare_threshold=None, row_factory=dict_row)
    with psycopg.connect(**settings) as db:
        db.execute("SET LOCAL lock_timeout = '4s'")
        db.execute("SET LOCAL statement_timeout = '10s'")
        yield db


class Ledger:
    """Reuse parameterized intake and audit statements. Acquire write locks only for the relevant log."""
    def __init__(self, db):
        self.db = db

    def execute(self, query, args=()):
        if query == "BEGIN":
            return self.db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        if query == "BEGIN IMMEDIATE":
            return self.db.execute("SELECT pg_advisory_xact_lock(hashtext(current_schema()))")
        return self.db.execute(query.replace("?", "%s"), args)

    def executescript(self, ddl):
        for statement in ddl.split(";"):
            if not statement.strip() or statement.strip().startswith("PRAGMA"):
                continue
            self.db.execute(statement.replace("approvals (", "approvals (rowid BIGSERIAL UNIQUE,")
                            .replace("audit_records (", "audit_records (rowid BIGSERIAL UNIQUE,"))


@contextmanager
def audit_db(routing=False):
    with transaction() as db:
        if routing:
            db.execute("SET LOCAL search_path TO hs_routing")
        else:
            db.execute("SET LOCAL search_path TO hs_audit")
        yield Ledger(db)


def initialize():
    from backend.app.audit import AuditLedger
    from backend.intake_demo import DemoLedger
    from backend.agents.store import PostgresStore
    from pathlib import Path

    with transaction() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('hs_init'))")
        db.execute("CREATE TABLE IF NOT EXISTS hs_site (singleton boolean PRIMARY KEY CHECK(singleton), name text NOT NULL)")
        db.execute("INSERT INTO hs_site VALUES(true,%s) ON CONFLICT DO NOTHING", (tenant(),))
        if db.execute("SELECT name FROM hs_site").fetchone()["name"] != tenant():
            raise RuntimeError("Use a separate trial database for each tenant")
        db.execute("CREATE SCHEMA IF NOT EXISTS hs_routing")
        db.execute("CREATE SCHEMA IF NOT EXISTS hs_audit")
        db.execute(Path(__file__).with_name("schema.sql").read_text())
    for routing in (True, False):
        with audit_db(routing) as ledger:
            AuditLedger._initialize(ledger)
    DemoLedger(Path("tmp/cluster/unused"))
    from backend.agents.checkpoints import CheckpointStore
    CheckpointStore(PostgresStore(os.environ["DATABASE_URL"]))
