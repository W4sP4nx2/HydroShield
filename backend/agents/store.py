"""Append-only record log with a hash chain. SQLite on a computer, Postgres when DATABASE_URL is set."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

from pydantic import BaseModel, ValidationError

from hydroshield.roles import DEMO_TENANT

from .contracts import ActionCard, Alert, CardSeen, HandoffRecord, IntakeRecord, Receipt, checked
from .run_contracts import AgentNote, CasePlan, RunLabel, RunRecord
from .tables import MIGRATIONS, migrate, write
from .team_contracts import CaseEvent, SavedMessage

LOG = logging.getLogger("hydroshield.agents")
KINDS: dict[str, type[BaseModel]] = {
    "receipt": Receipt, "handoff": HandoffRecord, "card": ActionCard, "alert": Alert, "acknowledgement": CardSeen,
    "intake": IntakeRecord,
    "plan": CasePlan, "run": RunRecord, "note": AgentNote, "label": RunLabel,
    "team_message": SavedMessage, "case_event": CaseEvent}
START = "0" * 64  # The first row has no row before it.
IDLE_CONNECTIONS = 2  # Few, because every copy of a hosted function keeps its own.
LOCAL_DATABASES = {"localhost", "127.0.0.1", "::1"}
COLUMNS = "seq, kind, item_key, recorded_at_utc, scope, body, previous_sha256, row_sha256"
TABLE = """CREATE TABLE IF NOT EXISTS agent_records (
  seq BIGINT PRIMARY KEY, kind TEXT NOT NULL, item_key TEXT NOT NULL, recorded_at_utc TEXT NOT NULL,
  scope TEXT NOT NULL, body TEXT NOT NULL, previous_sha256 TEXT NOT NULL, row_sha256 TEXT NOT NULL,
  UNIQUE (kind, scope, item_key))"""


class StoreUnavailable(RuntimeError):
    """The record store did not answer. The text is safe to show."""

    def __init__(self) -> None:
        super().__init__("The record store did not answer, so nothing was recorded. Try again.")


class Row(NamedTuple):
    seq: int
    kind: str
    item_key: str
    recorded_at_utc: str
    scope: str
    body: str
    previous_sha256: str
    row_sha256: str

    @property
    def tenant(self) -> str:
        return tenant_of(self.scope)


def owner(tenant: str, visitor: str) -> str:
    """The stored scope. The demo tenant keeps its original form, so its earlier rows stay valid in the hash chain."""
    return visitor if tenant == DEMO_TENANT else f"{tenant}:{visitor}"


def tenant_of(scope: str) -> str:
    return scope.partition(":")[0] if ":" in scope else DEMO_TENANT


class Item(NamedTuple):
    """One thing to record. The same kind, scope and key is recorded once."""

    kind: str
    key: str
    body: dict
    at: str | None = None


def row_hash(*values: object) -> str:
    """Hash every column and the hash of the row before it."""
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


class RecordLog:
    """The same statements run on both databases. Only connecting and locking differ."""

    name, mark, errors, version = "", "?", (), 0

    def _open(self) -> Any:
        raise NotImplementedError

    def _lock(self, db: Any) -> None:
        raise NotImplementedError

    def _protect(self, run: Any, table: str) -> None:
        """Make the database itself refuse a change to a recorded row."""
        raise NotImplementedError

    def _close(self, db: Any, finished: bool) -> None:
        db.close()  # Closing without a commit undoes a half-finished change.

    def _prepare(self) -> None:
        with self.change() as run:
            run(TABLE)
            self._protect(run, "agent_records")
            self.version = migrate(run, self._protect)

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        db, finished = None, False
        try:
            db = self._open()
            yield db
            db.commit()
            finished = True
        except self.errors as error:
            LOG.error(json.dumps({"event": "record_store_error", "store": self.name, "type": type(error).__name__}))
            raise StoreUnavailable from None
        finally:
            if db is not None:
                self._close(db, finished)

    @contextmanager
    def change(self) -> Iterator[Any]:
        """Run statements on other tables in the same database, in one change."""
        with self._connection() as db:
            self._lock(db)
            yield lambda statement, values=(): self._run(db, statement, values)

    def _run(self, db: Any, statement: str, values: tuple = ()) -> Any:
        return db.execute(statement.replace("?", self.mark), values)

    def append(self, scope: str, *items: Item) -> int:
        """Add all items in one change, or none. Return how many were new."""
        added = 0
        with self._connection() as db:
            self._lock(db)
            last = self._run(db, "SELECT seq, row_sha256 FROM agent_records ORDER BY seq DESC LIMIT 1").fetchone()
            seq, previous = last or (0, START)
            for item in items:
                if self._run(db, "SELECT 1 FROM agent_records WHERE kind = ? AND scope = ? AND item_key = ?",
                             (item.kind, scope, item.key)).fetchone():
                    continue
                seq, added = seq + 1, added + 1
                at = item.at or datetime.now(timezone.utc).isoformat()
                content = checked(KINDS[item.kind], item.body)
                body = json.dumps(content, sort_keys=True)
                values = (seq, item.kind, item.key, at, scope, body, previous)
                digest = row_hash(*values)
                self._run(db, f"INSERT INTO agent_records ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (*values, digest))
                write(partial(self._run, db), item.kind, content, scope, at, seq, previous, digest)
                previous = digest
        return added

    def rows(self, kind: str | None = None, scope: str | None = None, start: str | None = None,
             end: str | None = None, tenant: str | None = None) -> list[Row]:
        tests = [("kind = ?", kind), ("scope = ?", scope), ("substr(recorded_at_utc, 1, 10) >= ?", start),
                 ("substr(recorded_at_utc, 1, 10) <= ?", end)]
        used = [(text, value) for text, value in tests if value is not None]
        where = f" WHERE {' AND '.join(text for text, _ in used)}" if used else ""
        with self._connection() as db:
            found = self._run(db, f"SELECT {COLUMNS} FROM agent_records{where} ORDER BY seq",
                              tuple(value for _, value in used)).fetchall()
        rows = [Row(*row) for row in found]
        return rows if tenant is None else [row for row in rows if tenant_of(row.scope) == tenant]

    def read(self, statement: str, values: tuple = ()) -> list[dict]:
        """Read the plain tables. The statement is fixed text in our code, and every value is a parameter."""
        with self._connection() as db:
            found = self._run(db, statement, values)
            names = [column[0] for column in found.description]
            return [dict(zip(names, row, strict=True)) for row in found.fetchall()]

    def count(self) -> int:
        with self._connection() as db:
            return self._run(db, "SELECT COUNT(*) FROM agent_records").fetchone()[0]


class SqliteStore(RecordLog):
    name, errors = "SQLite", (sqlite3.Error, OSError)

    def __init__(self, path: Path) -> None:
        self._path = path
        self._prepare()

    def _protect(self, run: Any, table: str) -> None:
        for change in ("UPDATE", "DELETE"):
            run(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{change.lower()} BEFORE {change} "
                f"ON {table} BEGIN SELECT RAISE(ABORT, 'append only'); END")

    def _open(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=5)

    def _lock(self, db: sqlite3.Connection) -> None:
        db.execute("BEGIN IMMEDIATE")


class PostgresStore(RecordLog):
    name, mark = "Postgres", "%s"

    def __init__(self, url: str) -> None:
        import psycopg
        from psycopg.conninfo import conninfo_to_dict

        self._psycopg, self.errors = psycopg, (psycopg.Error, OSError)
        self._settings = {**conninfo_to_dict(url), "connect_timeout": 5}
        remote = self._settings.get("host") not in LOCAL_DATABASES
        if remote and self._settings.get("sslmode") not in ("require", "verify-ca", "verify-full"):
            self._settings["sslmode"] = "require"  # Never send records over a network unencrypted.
        self._idle: list[Any] = []
        if not self._ready():
            self._prepare()

    def _ready(self) -> bool:
        """True when this database already has every table, so a start changes nothing."""
        with self._connection() as db:
            if db.execute("SELECT to_regclass('agent_schema')").fetchone()[0] is None:
                return False
            self.version = db.execute("SELECT COALESCE(MAX(version), 0) FROM agent_schema").fetchone()[0]
            return self.version >= len(MIGRATIONS)

    def _protect(self, run: Any, table: str) -> None:
        run("""CREATE OR REPLACE FUNCTION agent_records_append_only() RETURNS trigger LANGUAGE plpgsql
               AS $$ BEGIN RAISE EXCEPTION 'append only'; END $$""")
        run(f"""CREATE OR REPLACE TRIGGER {table}_no_change BEFORE UPDATE OR DELETE OR TRUNCATE
                ON {table} FOR EACH STATEMENT EXECUTE FUNCTION agent_records_append_only()""")

    def _open(self) -> Any:
        """Reuse a waiting connection. A hosted function sleeps between requests, so check that it still answers."""
        while self._idle:
            try:
                db = self._idle.pop()
            except IndexError:
                break
            try:
                db.execute("SELECT 1")
                return db
            except self.errors:
                db.close()
        # A pooled address, such as Neon's, shares connections between clients, so nothing may be prepared in advance.
        return self._psycopg.connect(**self._settings, prepare_threshold=None)

    def _close(self, db: Any, finished: bool) -> None:
        if finished and len(self._idle) < IDLE_CONNECTIONS:
            self._idle.append(db)
        else:
            db.close()

    def _lock(self, db: Any) -> None:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('agent_records'))")


def open_store(state_dir: Path) -> RecordLog:
    """Postgres when DATABASE_URL is set. A failed database stops the start: records never split over two places."""
    url = os.getenv("DATABASE_URL")
    store: RecordLog = PostgresStore(url) if url else SqliteStore(state_dir / "agents.sqlite3")
    if not url:
        _import_old_receipts(store, state_dir / "decisions.jsonl")
    return store


def _import_old_receipts(store: RecordLog, ledger: Path) -> None:
    """Copy receipts from the earlier text file once. The file itself is left as it is."""
    if not ledger.is_file() or store.count():
        return
    items, skipped = [], 0
    for line in ledger.read_text(encoding="utf-8").splitlines():
        try:
            receipt = Receipt.model_validate_json(line).model_dump(mode="json")
            items.append(Item("receipt", receipt["review_id"], receipt, receipt["recorded_at_utc"]))
        except ValidationError:
            skipped += 1
    LOG.info(json.dumps({"event": "old_receipts_imported", "rows": store.append("local", *items), "skipped": skipped}))


def verify(store: RecordLog, saved_rows: int | None = None, saved_sha256: str | None = None) -> dict:
    """Recompute the chain. Compare with a saved row count and hash to notice rows removed from the end."""
    rows, previous, broken, checkpoint = store.rows(), START, None, None
    for number, row in enumerate(rows, 1):
        if row.seq != number or row.previous_sha256 != previous or row.row_sha256 != row_hash(*row[:-1]):
            broken = number
            break
        previous = row.row_sha256
        if number == saved_rows:
            checkpoint = previous
    matches = None if saved_rows is None else checkpoint is not None and checkpoint == saved_sha256
    return {"status": "BROKEN" if broken or matches is False else "INTACT", "store": store.name, "rows": len(rows),
            "head_sha256": rows[-1].row_sha256 if rows else START, "first_broken_row": broken, "matches_saved": matches}
