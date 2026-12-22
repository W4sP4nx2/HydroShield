"""Keep a visitor's intake decisions in Redis, so that every copy of the public site shows the same ones.

Each copy of a hosted function has its own disk. A decision saved there is missing from the next copy that answers.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from typing import Any

from hydroshield.sessions import RedisKeys

from .intake_rehearsal import Acknowledgement, HandoffApproval

LOG = logging.getLogger("hydroshield.intake")
SECONDS = 6 * 3600  # As long as the agents keep a visitor's records.
Key = tuple[str, str]


class LedgerUnavailable(RuntimeError):
    """The text is safe to show."""

    def __init__(self) -> None:
        super().__init__("Saved decisions do not answer at the moment. Try again in a minute.")


class SharedLedger:
    """The same calls as DemoLedger. The first decision for a run, case and evidence digest stays."""

    def __init__(self, keys: RedisKeys, tenant: str) -> None:
        self._keys, self._space = keys, f"hydroshield:{tenant}:intake"

    def _name(self, run_id: str) -> str:
        return f"{self._space}:{hashlib.sha256(run_id.encode()).hexdigest()[:32]}"

    def _safe(self, work: Callable[[], Any]) -> Any:
        try:
            return work()
        except self._keys.errors as error:
            LOG.error(json.dumps({"event": "intake_store_error", "type": type(error).__name__}))
            raise LedgerUnavailable from None

    @staticmethod
    def _open(text: str | None) -> dict[str, dict[str, dict]]:
        return json.loads(text) if text else {"acknowledgements": {}, "handoffs": {}}

    def read_snapshot(self, run_id: str) -> tuple[dict[Key, Acknowledgement], dict[Key, HandoffApproval]]:
        saved = self._open(self._safe(lambda: self._keys.get(self._name(run_id))))
        acknowledgements = [Acknowledgement(**row) for row in saved["acknowledgements"].values()]
        handoffs = [HandoffApproval(**row) for row in saved["handoffs"].values()]
        return ({(row.case_id, row.evidence_sha256): row for row in acknowledgements},
                {(row.case_id, row.evidence_sha256): row for row in handoffs})

    def read_acknowledgements(self, run_id: str) -> dict[Key, Acknowledgement]:
        return self.read_snapshot(run_id)[0]

    def _write(self, run_id: str, kind: str, row: Acknowledgement | HandoffApproval) -> dict:
        def work(text: str | None) -> tuple[str, int, dict]:
            saved = self._open(text)
            kept = saved[kind].setdefault(f"{row.case_id}:{row.evidence_sha256}", row.model_dump(mode="json"))
            return json.dumps(saved), SECONDS, kept
        return self._safe(lambda: self._keys.change(self._name(run_id), work))

    # `action` is the event for the local cluster, which the public site never joins.
    def write_acknowledgement(self, run_id: str, ack: Acknowledgement, action: None = None) -> Acknowledgement:
        return Acknowledgement(**self._write(run_id, "acknowledgements", ack))

    def write_handoff(self, run_id: str, approval: HandoffApproval, action: None = None) -> HandoffApproval:
        return HandoffApproval(**self._write(run_id, "handoffs", approval))
