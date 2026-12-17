"""Remove old working data. Records of decisions are never removed here unless the owner sets a number of days.

Working data: the saved steps of unfinished runs after a week, and visitor files that a stopped process left behind after a day.
Records: with HYDROSHIELD_KEEP_RECORD_DAYS set, a log on this computer that is older than that moves to an archive file at the next
start, and a new log begins. An archive is removed once its newest record is that old too. So a record stays for at least that many
days, and each file keeps its whole hash chain. Redis removes its copies by itself after a few hours.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

LOG = logging.getLogger("hydroshield.agents")
SETTING = "HYDROSHIELD_KEEP_RECORD_DAYS"
MIN_DAYS = 30
LEFTOVER = timedelta(days=1)


def keep_days() -> int | None:
    """None, the default, keeps every record. A wrong value stops the start, so nothing is removed by mistake."""
    value = os.getenv(SETTING, "").strip()
    if not value:
        return None
    if not value.isdecimal() or int(value) < MIN_DAYS:
        raise ValueError(f"{SETTING} must be a number of days, {MIN_DAYS} or more.")
    return int(value)


def _ends(path: Path) -> tuple[str, str] | None:
    """The times of the first and the last record in a log file."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        first, last = db.execute("SELECT MIN(recorded_at_utc), MAX(recorded_at_utc) FROM agent_records").fetchone()
    except sqlite3.DatabaseError:
        return None  # Not one of our logs. Leave it alone.
    finally:
        db.close()
    return (first, last) if first else None


def sweep(state_dir: Path, now: datetime | None = None) -> dict[str, int]:
    """Run at each start, before the log is opened."""
    now, done = now or datetime.now(UTC), {"leftovers": 0, "archived": 0, "removed": 0}
    for path in [*state_dir.glob("visitors/*.sqlite3"), *state_dir.glob("empty-*.sqlite3")]:
        if now.timestamp() - path.stat().st_mtime > LEFTOVER.total_seconds():
            path.unlink(missing_ok=True)
            done["leftovers"] += 1
    if days := keep_days():
        limit, log, archive = (now - timedelta(days=days)).isoformat(), state_dir / "agents.sqlite3", state_dir / "archive"
        if log.is_file() and (ends := _ends(log)) and ends[0] < limit:
            archive.mkdir(exist_ok=True)
            log.rename(archive / f"agents-{now:%Y%m%d-%H%M%S}.sqlite3")
            done["archived"] += 1
        for path in archive.glob("agents-*.sqlite3"):
            if (ends := _ends(path)) and ends[1] < limit:
                path.unlink()
                done["removed"] += 1
    if any(done.values()):
        LOG.info(json.dumps({"event": "cleanup", **done}))
    return done
