"""Let every copy of a hosted service see a visitor's records, through Redis. Short-lived by design.

A visitor's records are one small SQLite file: the same log, tables and saved steps as on your own computer. Each request
loads that file and each change saves it back, packed and signed, for a few hours. Redis may lose it at any time, so this is
never the permanent record. DATABASE_URL (Postgres) is, and it wins when both are set.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import sqlite3
import zlib
from collections import OrderedDict
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from flask import Flask, Response, g, request

from .http_input import RequestError
from .store import LOCAL_DATABASES, SqliteStore
from .tables import MIGRATIONS

LOG = logging.getLogger("hydroshield.agents")
HOURS = 6
MAX_BYTES, MAX_FILE = 512 * 1024, 16 * 1024 * 1024  # Packed and unpacked. A visitor with six reviews needs about 30 KB packed.
CONNECTIONS = 3  # For each copy. The free Redis plan allows 30 in all.
HOLD_SECONDS, WAIT_SECONDS = 70, 50  # A change may take as long as a function may run.
OPEN_PATHS = ("/health", "/ready", "/static/", "/api/hooks/")
KEEP_LAST_STEP = (
    "DELETE FROM agent_checkpoints WHERE checkpoint_id NOT IN (SELECT MAX(checkpoint_id) FROM agent_checkpoints GROUP BY thread_id, ns)",
    "DELETE FROM agent_checkpoint_writes WHERE checkpoint_id NOT IN (SELECT checkpoint_id FROM agent_checkpoints)")
CURRENT: ContextVar[Path | None] = ContextVar("visitor_records", default=None)


def redis_address() -> str | None:
    """REDIS_URL, or the same name with the prefix that the Vercel integration was given."""
    return os.getenv("REDIS_URL") or next((value for name, value in sorted(os.environ.items()) if name.endswith("_REDIS_URL") and value), None)


def problem(url: str) -> str | None:
    """Why an address may not be used. The address itself is never shown."""
    parts = urlsplit(url)
    if parts.scheme not in ("redis", "rediss"):
        return "The Redis address is not valid."
    if parts.scheme == "redis" and parts.hostname not in LOCAL_DATABASES and os.getenv("HYDROSHIELD_ALLOW_PLAIN_REDIS") != "1":
        return "The Redis connection is not encrypted, so it is not used. Use a plan with TLS, or allow it with HYDROSHIELD_ALLOW_PLAIN_REDIS=1."
    return None


class VisitorStore(SqliteStore):
    """A record store that works on the file of the visitor whose request is running."""

    def __init__(self, state_dir: Path, url: str) -> None:
        self._folder = state_dir / "visitors"
        self._folder.mkdir(parents=True, exist_ok=True)
        super().__init__(state_dir / f"empty-{uuid4().hex}.sqlite3")
        self.trouble, self._redis, self._errors = problem(url), None, (OSError,)
        self._local: OrderedDict[str, bytes] = OrderedDict()  # Used only while Redis does not answer.
        if not self.trouble:
            import redis
            from redis.backoff import ExponentialBackoff
            from redis.retry import Retry

            self._errors = (redis.RedisError, OSError)
            pool = redis.BlockingConnectionPool.from_url(
                url, max_connections=CONNECTIONS, timeout=5, socket_timeout=4, socket_connect_timeout=4, health_check_interval=30,
                retry=Retry(ExponentialBackoff(cap=1, base=0.1), 2), retry_on_error=[redis.ConnectionError, redis.TimeoutError])
            self._redis = redis.Redis(connection_pool=pool)

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(CURRENT.get() or self._path, timeout=5)
        db.execute("PRAGMA trusted_schema = OFF")
        return db

    def attach(self, app: Flask, visitor, tenant: str) -> None:
        """Load the visitor's file before each request and save it after each change."""
        template = self._path.read_bytes()

        @app.before_request
        def load() -> None:
            if request.path.startswith(OPEN_PATHS) or not (cookie := visitor()):
                return
            g.records_key = f"hydroshield:{tenant}:{len(MIGRATIONS)}:{hashlib.sha256(cookie.encode()).hexdigest()[:32]}"
            g.records_sign = hashlib.sha256(f"records:{cookie}".encode()).digest()
            g.records_lock = self._take(g.records_key) if request.method not in ("GET", "HEAD", "OPTIONS") else None
            g.records_file = self._folder / f"{uuid4().hex}.sqlite3"
            g.records_file.write_bytes(self._load(g.records_key, g.records_sign) or template)
            g.records_token = CURRENT.set(g.records_file)

        @app.after_request
        def save(response: Response) -> Response:
            if "records_file" in g and request.method not in ("GET", "HEAD", "OPTIONS"):
                self._save(g.records_key, g.records_sign, g.records_file)
            return response

        @app.teardown_request
        def clean(_: BaseException | None) -> None:
            if token := g.pop("records_token", None):
                CURRENT.reset(token)
            if path := g.pop("records_file", None):
                path.unlink(missing_ok=True)
            if lock := g.pop("records_lock", None):
                try:
                    lock.release()
                except self._errors:
                    pass  # It ends by itself.

    def _failed(self, error: Exception) -> None:
        LOG.error(json.dumps({"event": "shared_records_error", "type": type(error).__name__}))

    def _take(self, key: str):
        """One change at a time for each visitor, over all copies of the service."""
        if self._redis is None:
            return None
        lock = self._redis.lock(f"{key}:busy", timeout=HOLD_SECONDS, sleep=0.25, blocking_timeout=WAIT_SECONDS)
        try:
            taken = lock.acquire()
        except self._errors as error:
            self._failed(error)
            return None
        if not taken:
            raise RequestError(503, "Another step of yours is still running. Try again in a minute.")
        return lock

    def _load(self, key: str, sign: bytes) -> bytes | None:
        packed = None
        if self._redis is not None:
            try:
                packed = self._redis.get(key)
            except self._errors as error:
                self._failed(error)
                packed = self._local.get(key)
        else:
            packed = self._local.get(key)
        if not packed or len(packed) > MAX_BYTES or not hmac.compare_digest(packed[:32], hmac.digest(sign, packed[32:], "sha256")):
            return None
        unpacked = zlib.decompressobj().decompress(packed[32:], MAX_FILE)
        return unpacked if unpacked.startswith(b"SQLite format 3\x00") else None

    def _save(self, key: str, sign: bytes, path: Path) -> None:
        db = sqlite3.connect(path, isolation_level=None)
        try:
            for statement in (*KEEP_LAST_STEP, "VACUUM"):
                db.execute(statement)
        finally:
            db.close()
        body = zlib.compress(path.read_bytes(), 6)
        packed = hmac.digest(sign, body, "sha256") + body
        if len(packed) > MAX_BYTES:
            raise RequestError(503, "This demo session is full. Open the site in a new private window to start again.")
        self._local[key] = packed
        self._local.move_to_end(key)
        while len(self._local) > 50:
            self._local.popitem(last=False)
        if self._redis is not None:
            try:
                self._redis.set(key, packed, ex=HOURS * 3600)
            except self._errors as error:
                self._failed(error)

    def status(self) -> tuple[str, bool]:
        """One sentence for /ready, and whether every copy shares the records."""
        if self.trouble:
            return f"{self.trouble} Each copy of the service keeps its own records.", False
        try:
            self._redis.ping()
        except self._errors as error:
            self._failed(error)
            return "Redis does not answer. Each copy of the service keeps its own records until it does.", False
        return f"Redis answered. Records are shared for {HOURS} hours and can be lost when it restarts.", True


def main() -> None:
    """Check the Redis address from the environment or .env, and time it. The address is never shown."""
    import tempfile
    from time import perf_counter

    from .settings import read_settings

    found = read_settings().redis_url
    url = redis_address() or (found.get_secret_value() if found else None)
    if not url:
        raise SystemExit("REDIS_URL is not set. Add it to .env, or set it in this terminal.")
    print(f"Encrypted connection: {'yes' if urlsplit(url).scheme == 'rediss' else 'NO'}")
    with tempfile.TemporaryDirectory() as folder:
        store = VisitorStore(Path(folder), url)
        text, shared = store.status()
        print(text)
        if shared:
            times = []
            for _ in range(20):
                started = perf_counter()
                store._redis.ping()
                times.append((perf_counter() - started) * 1000)
            print(f"Round trip: median {sorted(times)[10]:.0f} ms from this computer.")


if __name__ == "__main__":
    main()
