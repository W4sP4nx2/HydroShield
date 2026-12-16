"""Keep LangGraph checkpoints beside the record log, so a run continues after a failure or a restart.

Checkpoints are working state, not records: old ones are removed. Decisions live in the append-only log.
"""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Iterator, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from langgraph.checkpoint.base import (
    WRITES_IDX_MAP, BaseCheckpointSaver, CheckpointTuple, get_checkpoint_id, get_checkpoint_metadata)
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from .store import RecordLog

KEEP_DAYS = 7
TABLES = (
    """CREATE TABLE IF NOT EXISTS agent_checkpoints (
  thread_id TEXT NOT NULL, ns TEXT NOT NULL, checkpoint_id TEXT NOT NULL, parent_id TEXT, saved_at TEXT NOT NULL,
  body TEXT NOT NULL, metadata TEXT NOT NULL, PRIMARY KEY (thread_id, ns, checkpoint_id))""",
    """CREATE TABLE IF NOT EXISTS agent_checkpoint_writes (
  thread_id TEXT NOT NULL, ns TEXT NOT NULL, checkpoint_id TEXT NOT NULL, task_id TEXT NOT NULL, idx INTEGER NOT NULL,
  channel TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (thread_id, ns, checkpoint_id, task_id, idx))""")
SPOT = "thread_id = ? AND ns = ? AND checkpoint_id = ?"


class CheckpointStore(BaseCheckpointSaver):
    def __init__(self, log: RecordLog) -> None:
        # Plain JSON-like values only: a changed row can never load a Python object.
        super().__init__(serde=JsonPlusSerializer(pickle_fallback=False, allowed_msgpack_modules=None))
        self._log = log
        with log.change() as run:
            for table in TABLES:
                run(table)

    def _pack(self, value: Any) -> str:
        kind, data = self.serde.dumps_typed(value)
        return json.dumps([kind, base64.b64encode(data).decode()])

    def _unpack(self, text: str) -> Any:
        kind, data = json.loads(text)
        return self.serde.loads_typed((kind, base64.b64decode(data)))

    def prune(self) -> None:
        """Remove checkpoints older than a week."""
        limit = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat()
        with self._log.change() as run:
            old = "SELECT thread_id FROM agent_checkpoints GROUP BY thread_id HAVING MAX(saved_at) < ?"
            run(f"DELETE FROM agent_checkpoint_writes WHERE thread_id IN ({old})", (limit,))
            run(f"DELETE FROM agent_checkpoints WHERE thread_id IN ({old})", (limit,))

    def put(self, config, checkpoint, metadata, new_versions):
        place = config["configurable"]
        key = (place["thread_id"], place.get("checkpoint_ns", ""), checkpoint["id"])
        with self._log.change() as run:
            run(f"DELETE FROM agent_checkpoints WHERE {SPOT}", key)
            run("INSERT INTO agent_checkpoints (thread_id, ns, checkpoint_id, parent_id, saved_at, body, metadata) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", (*key, place.get("checkpoint_id"), datetime.now(timezone.utc).isoformat(),
                                               self._pack(checkpoint), self._pack(get_checkpoint_metadata(config, metadata))))
        return self._config(*key)

    def put_writes(self, config, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = "") -> None:
        place = config["configurable"]
        key = (place["thread_id"], place.get("checkpoint_ns", ""), place["checkpoint_id"], task_id)
        with self._log.change() as run:
            for number, (channel, value) in enumerate(writes):
                number = WRITES_IDX_MAP.get(channel, number)
                if number < 0:  # An error or an answer to a waiting step replaces the earlier one.
                    run(f"DELETE FROM agent_checkpoint_writes WHERE {SPOT} AND task_id = ? AND idx = ?", (*key, number))
                run("INSERT INTO agent_checkpoint_writes (thread_id, ns, checkpoint_id, task_id, idx, channel, value) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING", (*key, number, channel, self._pack(value)))

    @staticmethod
    def _config(thread_id: str, ns: str, checkpoint_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id, "checkpoint_ns": ns, "checkpoint_id": checkpoint_id}}

    def list(self, config, *, filter=None, before=None, limit=None) -> Iterator[CheckpointTuple]:  # noqa: A002
        tests, values = [], []
        if config:
            place = config["configurable"]
            tests, values = ["thread_id = ?", "ns = ?"], [place["thread_id"], place.get("checkpoint_ns", "")]
            if wanted := get_checkpoint_id(config):
                tests.append("checkpoint_id = ?")
                values.append(wanted)
        if before and (end := get_checkpoint_id(before)):
            tests.append("checkpoint_id < ?")
            values.append(end)
        where = f" WHERE {' AND '.join(tests)}" if tests else ""
        cut = f" LIMIT {int(limit)}" if limit is not None and not filter else ""
        found = []
        with self._log.change() as run:
            for row in run("SELECT thread_id, ns, checkpoint_id, parent_id, body, metadata FROM agent_checkpoints"
                           f"{where} ORDER BY checkpoint_id DESC{cut}", tuple(values)).fetchall():
                metadata = self._unpack(row[5])
                if filter and any(metadata.get(name) != value for name, value in filter.items()):
                    continue
                writes = run(f"SELECT task_id, channel, value FROM agent_checkpoint_writes WHERE {SPOT} "
                             "ORDER BY task_id, idx", tuple(row[:3])).fetchall()
                found.append(CheckpointTuple(
                    config=self._config(*row[:3]), checkpoint=self._unpack(row[4]), metadata=metadata,
                    parent_config=self._config(row[0], row[1], row[3]) if row[3] else None,
                    pending_writes=[(task, channel, self._unpack(value)) for task, channel, value in writes]))
                if limit is not None and len(found) >= limit:
                    break
        yield from found

    def get_tuple(self, config) -> CheckpointTuple | None:
        return next(self.list(config, limit=1), None)

    def delete_thread(self, thread_id: str) -> None:
        with self._log.change() as run:
            for table in ("agent_checkpoint_writes", "agent_checkpoints"):
                run(f"DELETE FROM {table} WHERE thread_id = ?", (thread_id,))

    # The Flask service is synchronous. These only complete the interface.
    async def aget_tuple(self, config):
        return self.get_tuple(config)

    async def alist(self, config, *, filter=None, before=None, limit=None) -> AsyncIterator[CheckpointTuple]:  # noqa: A002
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(self, config, checkpoint, metadata, new_versions):
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes, task_id, task_path="") -> None:
        self.put_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)
