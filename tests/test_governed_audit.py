from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.app import audit
from backend.app.audit import ApprovalInvalid, AuditConflict, AuditLedger
from backend.app.auth import Principal, Role


ANALYST = Principal("analyst-1", frozenset({Role.ANALYST}))
APPROVER = Principal("approver-1", frozenset({Role.APPROVER}))
RECORDER = Principal("recorder-1", frozenset({Role.RECORDER}))
RECORD = {
    "record_type": "EVIDENCE_NOTE",
    "status": "NEEDS_HUMAN_REVIEW",
    "note": "Review the scoped evidence before any operational interpretation.",
    "evidence_ids": ["SOP-1"],
}


def _ledger(tmp_path: Path) -> AuditLedger:
    return AuditLedger(tmp_path / "audit.sqlite3", b"test-signing-key")


def _review(ledger: AuditLedger, review_id: str = "review-1") -> None:
    ledger.create_review(
        review_id=review_id,
        principal=ANALYST,
        release_id="release-1",
        jurisdiction="city-a",
        basin_id="basin-a",
        summary="Scoped evidence review",
        proposed_record=RECORD,
    )


def test_approval_and_commit_require_separate_principals(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _review(ledger)
    receipt = ledger.approve("review-1", APPROVER, expires_in_seconds=900)
    committed = ledger.commit(
        review_id="review-1",
        principal=RECORDER,
        approval_receipt=receipt["approval_receipt"],
        record=RECORD,
    )
    assert committed["record"]["status"] == "NEEDS_HUMAN_REVIEW"
    assert len(committed["record_hash"]) == 64
    stored = ledger.get_review("review-1")
    assert stored is not None
    assert stored["record"]["committed_by"] == "recorder-1"


def test_commit_rejects_modified_record_and_receipt_reuse(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _review(ledger)
    receipt = ledger.approve("review-1", APPROVER, expires_in_seconds=900)
    with pytest.raises(ApprovalInvalid, match="differs"):
        ledger.commit(
            review_id="review-1",
            principal=RECORDER,
            approval_receipt=receipt["approval_receipt"],
            record={**RECORD, "status": "CLOSED"},
        )
    ledger.commit(
        review_id="review-1",
        principal=RECORDER,
        approval_receipt=receipt["approval_receipt"],
        record=RECORD,
    )
    with pytest.raises(ApprovalInvalid, match="already been used"):
        ledger.commit(
            review_id="review-1",
            principal=RECORDER,
            approval_receipt=receipt["approval_receipt"],
            record=RECORD,
        )


def test_creator_cannot_self_approve_and_approver_cannot_commit(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _review(ledger)
    with pytest.raises(AuditConflict, match="creator"):
        ledger.approve("review-1", ANALYST, expires_in_seconds=900)
    receipt = ledger.approve("review-1", APPROVER, expires_in_seconds=900)
    with pytest.raises(AuditConflict, match="approver"):
        ledger.commit(
            review_id="review-1",
            principal=APPROVER,
            approval_receipt=receipt["approval_receipt"],
            record=RECORD,
        )


@pytest.mark.parametrize("clock_steps", [(1, 1, 1), (2, 1, 0)], ids=["tied", "backwards"])
def test_audit_chain_follows_sqlite_append_order_after_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock_steps: tuple[int, ...],
) -> None:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(audit, "_utc_now", lambda: start)
    ledger = _ledger(tmp_path)
    approvals = {}
    for index in range(len(clock_steps)):
        review_id = f"review-{index}"
        _review(ledger, review_id)
        approvals[review_id] = ledger.approve(review_id, APPROVER, expires_in_seconds=900)

    records = []
    for review_id, step in zip(approvals, clock_steps, strict=True):
        commit_time = start + timedelta(seconds=step)
        monkeypatch.setattr(audit, "_utc_now", lambda: commit_time)
        records.append(_ledger(tmp_path).commit(
            review_id=review_id,
            principal=RECORDER,
            approval_receipt=approvals[review_id]["approval_receipt"],
            record=RECORD,
        ))

    with sqlite3.connect(ledger.path) as connection:
        links = connection.execute(
            "SELECT record_hash, previous_hash FROM audit_records ORDER BY rowid"
        ).fetchall()
    hashes = [item["record_hash"] for item in records]
    assert links == list(zip(hashes, [None, *hashes[:-1]], strict=True))
    assert [item["committed_at_utc"] for item in records] == [
        (start + timedelta(seconds=step)).isoformat() for step in clock_steps
    ]


def test_commit_checks_expiry_when_it_reserves_the_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    now = start
    monkeypatch.setattr(audit, "_utc_now", lambda: now)
    ledger = _ledger(tmp_path)
    _review(ledger)
    receipt = ledger.approve("review-1", APPROVER, expires_in_seconds=1)
    connect = ledger._connection

    def advance_clock(statement):
        nonlocal now
        if statement == "BEGIN IMMEDIATE":
            now = start + timedelta(seconds=1)

    @contextmanager
    def connection_with_clock():
        with connect() as connection:
            connection.set_trace_callback(advance_clock)
            yield connection

    with monkeypatch.context() as clock:
        clock.setattr(ledger, "_connection", connection_with_clock)
        with pytest.raises(ApprovalInvalid, match="expired"):
            ledger.commit(
                review_id="review-1",
                principal=RECORDER,
                approval_receipt=receipt["approval_receipt"],
                record=RECORD,
            )
    review = ledger.get_review("review-1")
    assert review["approval"]["used_at_utc"] is None
    assert review["record"] is None
