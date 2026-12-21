"""Rehearse a read-only SQLite snapshot import on an empty, isolated PostgreSQL trial database."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from psycopg import sql

from backend.agents.store import START, row_hash
from backend.agents.tables import write
from backend.app.audit import _canonical_json, _sha256_text
from .db import transaction

TABLES = {
    "intake": ("intake_acknowledgement_receipts", "intake_handoff_receipts"),
    "agents": ("agent_records", "agent_checkpoints", "agent_checkpoint_writes"),
    "routing": ("reviews", "approvals", "audit_records"),
    "audit": ("reviews", "approvals", "audit_records"),
}


def check_chain(table, rows):
    if table == "agent_records":
        previous = START
        for number, row in enumerate(rows, 1):
            if (row["seq"] != number or row["previous_sha256"] != previous or
                    row["row_sha256"] != row_hash(*tuple(row.values())[:-1])):
                raise ValueError("Invalid agent record chain")
            previous = row["row_sha256"]
    elif table == "audit_records":
        previous = None
        for row in rows:
            envelope = {k: v for k, v in row.items() if k not in ("record_json", "record_hash")}
            envelope["record"] = json.loads(row["record_json"])
            if row["previous_hash"] != previous or row["record_hash"] != _sha256_text(_canonical_json(envelope)):
                raise ValueError("Invalid audit record chain")
            previous = row["record_hash"]


def rehearse(snapshots: dict[str, Path]):
    """Never guess a scope, signing key or missing history. Verify before committing any import."""
    counts = {}
    with transaction() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('agent_records'))")
        for name, path in snapshots.items():
            schema = {"audit": "hs_audit", "routing": "hs_routing"}.get(name, "public")
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as src:
                src.row_factory = sqlite3.Row
                src.execute("BEGIN")
                for table in TABLES[name]:
                    qualified = sql.Identifier(schema, table)
                    exists = src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
                    if not exists:
                        raise ValueError(f"Missing snapshot table {table}")
                    if db.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(qualified)).fetchone():
                        raise ValueError("Rehearsal requires empty target tables")
                    # Table names come only from TABLES. Preserve the exact source append order.
                    rows = [dict(row) for row in src.execute(f'SELECT * FROM "{table}" ORDER BY rowid')]
                    check_chain(table, rows)
                    if rows:
                        columns = sql.SQL(",").join(map(sql.Identifier, rows[0]))
                        statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                            qualified, columns, sql.SQL(",").join(sql.Placeholder() for _ in rows[0]))
                        for row in rows:
                            db.execute(statement, tuple(row.values()))
                            if table == "agent_records":
                                write(lambda query, args: db.execute(query.replace("?", "%s"), args),
                                      row["kind"], json.loads(row["body"]), row["scope"], row["recorded_at_utc"],
                                      row["seq"], row["previous_sha256"], row["row_sha256"])
                        actual = db.execute(sql.SQL("SELECT {} FROM {}").format(columns, qualified)).fetchall()
                        if sorted(map(_canonical_json, actual)) != sorted(map(_canonical_json, rows)):
                            raise ValueError("Rehearsal verification failed")
                    counts[name + "." + table] = len(rows)
    return counts
