from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from hydroshield import cluster
from .auth import Principal


class AuditConflict(RuntimeError):
    pass


class ApprovalInvalid(RuntimeError):
    pass


def _canonical_json(value: Mapping[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class AuditLedger:
    """Append-only review ledger with approval-bound, parameterized writes."""

    def __init__(self, path: Path | str, signing_key: bytes | None):
        self.path = Path(path)
        self._signing_key = signing_key

    @property
    def enabled(self) -> bool:
        return self._signing_key is not None

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        if cluster.enabled():
            from backend.cluster.db import audit_db
            with audit_db(self.path.name.endswith(".routing.sqlite3")) as ledger:
                yield ledger
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            self._initialize(connection)
            yield connection
            connection.commit()
        finally:
            connection.close()

    @staticmethod
    def _initialize(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS reviews (
                review_id TEXT PRIMARY KEY,
                created_by TEXT NOT NULL,
                release_id TEXT NOT NULL,
                jurisdiction TEXT NOT NULL,
                basin_id TEXT NOT NULL,
                summary TEXT NOT NULL,
                proposed_json TEXT NOT NULL,
                proposal_sha256 TEXT NOT NULL,
                created_at_utc TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS approvals (
                receipt_id TEXT PRIMARY KEY,
                review_id TEXT NOT NULL REFERENCES reviews(review_id),
                approved_by TEXT NOT NULL,
                token_sha256 TEXT NOT NULL UNIQUE,
                proposal_sha256 TEXT NOT NULL,
                expires_at_utc TEXT NOT NULL,
                used_at_utc TEXT
            );
            CREATE TABLE IF NOT EXISTS audit_records (
                record_id TEXT PRIMARY KEY,
                review_id TEXT NOT NULL UNIQUE REFERENCES reviews(review_id),
                committed_by TEXT NOT NULL,
                record_json TEXT NOT NULL,
                committed_at_utc TEXT NOT NULL,
                previous_hash TEXT,
                record_hash TEXT NOT NULL UNIQUE
            );
            """
        )

    def create_review(
        self,
        *,
        review_id: str,
        principal: Principal,
        release_id: str,
        jurisdiction: str,
        basin_id: str,
        summary: str,
        proposed_record: Mapping[str, Any],
    ) -> dict[str, Any]:
        proposed_json = _canonical_json(proposed_record)
        digest = _sha256_text(proposed_json)
        created_at = _utc_now().isoformat()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT * FROM reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
            if existing is not None:
                if existing["proposal_sha256"] != digest:
                    raise AuditConflict("review_id already binds a different proposal")
                return self._review_row(connection, existing)
            connection.execute(
                """
                INSERT INTO reviews (
                    review_id, created_by, release_id, jurisdiction, basin_id,
                    summary, proposed_json, proposal_sha256, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    review_id,
                    principal.principal_id,
                    release_id,
                    jurisdiction,
                    basin_id,
                    summary,
                    proposed_json,
                    digest,
                    created_at,
                ),
            )
            row = connection.execute(
                "SELECT * FROM reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
            return self._review_row(connection, row)

    def get_review(self, review_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
            return None if row is None else self._review_row(connection, row)

    def approve(
        self,
        review_id: str,
        principal: Principal,
        *,
        expires_in_seconds: int,
    ) -> dict[str, str]:
        self._require_key()
        now = _utc_now()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            review = connection.execute(
                "SELECT * FROM reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
            if review is None:
                raise KeyError(review_id)
            if review["created_by"] == principal.principal_id:
                raise AuditConflict("review creator cannot approve the same proposal")
            if connection.execute(
                "SELECT 1 FROM audit_records WHERE review_id = ?", (review_id,)
            ).fetchone():
                raise AuditConflict("review already has a committed audit record")
            existing = connection.execute(
                """SELECT receipt_id FROM approvals
                   WHERE review_id = ? AND used_at_utc IS NULL AND expires_at_utc > ?""",
                (review_id, now.isoformat()),
            ).fetchone()
            if existing is not None:
                raise AuditConflict("review already has an unused approval receipt")
            receipt_id = str(uuid.uuid4())
            expires_at_utc = (now + timedelta(seconds=expires_in_seconds)).isoformat()
            token = self._approval_token(
                review,
                receipt_id,
                principal.principal_id,
                expires_at_utc,
            )
            connection.execute(
                """
                INSERT INTO approvals (
                    receipt_id, review_id, approved_by, token_sha256,
                    proposal_sha256, expires_at_utc, used_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    receipt_id,
                    review_id,
                    principal.principal_id,
                    _sha256_text(token),
                    review["proposal_sha256"],
                    expires_at_utc,
                ),
            )
        return {"receipt_id": receipt_id, "approval_receipt": token}

    def _approval_token(
        self,
        review: sqlite3.Row,
        receipt_id: str,
        approved_by: str,
        expires_at_utc: str,
    ) -> str:
        payload = {
            "schema_version": 1,
            "receipt_id": receipt_id,
            "review_id": review["review_id"],
            "approved_by": approved_by,
            "release_id": review["release_id"],
            "jurisdiction": review["jurisdiction"],
            "basin_id": review["basin_id"],
            "proposal_sha256": review["proposal_sha256"],
            "expires_at_utc": expires_at_utc,
        }
        encoded = _b64encode(_canonical_json(payload).encode("utf-8"))
        signature = _b64encode(
            hmac.new(
                self._require_key(), encoded.encode("ascii"), hashlib.sha256
            ).digest()
        )
        return f"{encoded}.{signature}"

    def commit_registered_approval(
        self, *, review_id: str, principal: Principal
    ) -> dict[str, Any]:
        """Commit the stored proposal through a registered receipt kept server-side."""
        if not principal.permits("review:commit"):
            raise ApprovalInvalid("the recorder role is required")
        with self._connection() as connection:
            review = connection.execute(
                "SELECT * FROM reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
            if review is None:
                raise KeyError(review_id)
            approval = connection.execute(
                """SELECT receipt_id, approved_by, expires_at_utc FROM approvals
                   WHERE review_id = ? AND used_at_utc IS NULL AND expires_at_utc > ?""",
                (review_id, _utc_now().isoformat()),
            ).fetchone()
            if approval is None:
                raise ApprovalInvalid(
                    "human approval is required before recording the audit"
                )
            token = self._approval_token(
                review,
                approval["receipt_id"],
                approval["approved_by"],
                approval["expires_at_utc"],
            )
            record = json.loads(review["proposed_json"])
        return self.commit(
            review_id=review_id,
            principal=principal,
            approval_receipt=token,
            record=record,
        )

    def commit(
        self,
        *,
        review_id: str,
        principal: Principal,
        approval_receipt: str,
        record: Mapping[str, Any],
    ) -> dict[str, Any]:
        payload = self._verify_token(approval_receipt)
        if payload.get("review_id") != review_id:
            raise ApprovalInvalid("approval receipt belongs to a different review")
        record_json = _canonical_json(record)
        proposal_digest = _sha256_text(record_json)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = _utc_now()
            review = connection.execute(
                "SELECT * FROM reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
            if review is None:
                raise KeyError(review_id)
            if proposal_digest != review["proposal_sha256"]:
                raise ApprovalInvalid(
                    "committed record differs from the approved proposal"
                )
            approval = connection.execute(
                "SELECT * FROM approvals WHERE token_sha256 = ?",
                (_sha256_text(approval_receipt),),
            ).fetchone()
            if approval is None or approval["receipt_id"] != payload.get("receipt_id"):
                raise ApprovalInvalid("approval receipt is not registered")
            if approval["used_at_utc"] is not None:
                raise ApprovalInvalid("approval receipt has already been used")
            expires_at = datetime.fromisoformat(str(approval["expires_at_utc"]))
            if expires_at <= now:
                raise ApprovalInvalid("approval receipt has expired")
            if approval["approved_by"] == principal.principal_id:
                raise AuditConflict("approver cannot commit the same proposal")
            # The writer lock serializes appends. Clock values can tie or move
            # backwards, while SQLite assigns rowids in this table's append order.
            prior = connection.execute(
                "SELECT record_hash FROM audit_records ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            previous_hash = None if prior is None else str(prior["record_hash"])
            record_id = str(uuid.uuid4())
            envelope = {
                "record_id": record_id,
                "review_id": review_id,
                "committed_by": principal.principal_id,
                "record": json.loads(record_json),
                "committed_at_utc": now.isoformat(),
                "previous_hash": previous_hash,
            }
            record_hash = _sha256_text(_canonical_json(envelope))
            connection.execute(
                """
                INSERT INTO audit_records (
                    record_id, review_id, committed_by, record_json,
                    committed_at_utc, previous_hash, record_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    review_id,
                    principal.principal_id,
                    record_json,
                    now.isoformat(),
                    previous_hash,
                    record_hash,
                ),
            )
            connection.execute(
                "UPDATE approvals SET used_at_utc = ? WHERE receipt_id = ?",
                (now.isoformat(), approval["receipt_id"]),
            )
        return {**envelope, "record_hash": record_hash}

    def _verify_token(self, token: str) -> dict[str, Any]:
        key = self._require_key()
        try:
            encoded, supplied_signature = token.split(".", maxsplit=1)
            expected = _b64encode(
                hmac.new(key, encoded.encode("ascii"), hashlib.sha256).digest()
            )
            if not hmac.compare_digest(supplied_signature, expected):
                raise ApprovalInvalid("approval receipt signature is invalid")
            payload = json.loads(_b64decode(encoded))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApprovalInvalid("approval receipt is malformed") from exc
        if not isinstance(payload, dict) or payload.get("schema_version") != 1:
            raise ApprovalInvalid("approval receipt schema is unsupported")
        return payload

    def _require_key(self) -> bytes:
        if self._signing_key is None:
            raise ApprovalInvalid("approval signing key is not configured")
        return self._signing_key

    @staticmethod
    def _review_row(connection: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        approval = connection.execute(
            """
            SELECT receipt_id, approved_by, expires_at_utc, used_at_utc
            FROM approvals WHERE review_id = ? ORDER BY rowid DESC LIMIT 1
            """,
            (row["review_id"],),
        ).fetchone()
        record = connection.execute(
            """
            SELECT record_id, committed_by, committed_at_utc, record_hash
            FROM audit_records WHERE review_id = ?
            """,
            (row["review_id"],),
        ).fetchone()
        return {
            "review_id": row["review_id"],
            "created_by": row["created_by"],
            "release_id": row["release_id"],
            "jurisdiction": row["jurisdiction"],
            "basin_id": row["basin_id"],
            "summary": row["summary"],
            "proposed_record": json.loads(row["proposed_json"]),
            "proposal_sha256": row["proposal_sha256"],
            "created_at_utc": row["created_at_utc"],
            "approval": None if approval is None else dict(approval),
            "record": None if record is None else dict(record),
        }
