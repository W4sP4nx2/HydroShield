"""Demo sign-in: a signed access token for ten minutes, and a session on the server that gives out the next one.

The role and the tenant come from the token, never from the request. The demo accounts have no password, so this shows how the
limits work and does not prove who somebody is. See docs/ADR-023-SIGN-IN-TOKENS-AND-SESSIONS.md.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
from collections.abc import Callable
from threading import Lock
from time import time
from typing import Any, Literal, NamedTuple

import jwt
from pydantic import Field, ValidationError, model_validator

from .redis_link import connect, problem, redis_address
from .roles import RoleId, RoleMatrix, RoleModel, TenantId, matrix

LOG = logging.getLogger("hydroshield.sessions")
ACCESS, REFRESH = "hydroshield_access", "hydroshield_refresh"  # Both cookies are closed to scripts and to other sites.
REFRESH_PATH = "/demo/session"  # The browser sends the refresh cookie to this address only.
ACCESS_SECONDS, IDLE_SECONDS, MAX_SECONDS = 600, 3600, 8 * 3600
GRACE_SECONDS = 30  # Two tabs may ask at the same moment, so the token just before the newest one still works this long.
MIN_SECRET = 32
MAX_LOCAL = 1000  # Sessions kept in memory without Redis.
ISSUER, ALGORITHM = "hydroshield", "HS256"
ACCOUNTS = {f"demo-{role}": role for role in RoleId if role is not RoleId.EVERYONE}
COOKIE_FORM = re.compile(r"([0-9a-f]{32})\.([\w-]{43})")
_LOCAL_SECRET = secrets.token_urlsafe(48)  # New for each start. Used only on a person's own computer.


class SessionEnded(PermissionError):
    """The text is safe to show."""

    def __init__(self) -> None:
        super().__init__("Your sign-in has ended. Sign in again at the top of the page.")


class SignInOff(RuntimeError):
    """The text is safe to show."""

    def __init__(self, text: str = "Sign-in is off on this site. Its owner has not set the signing secret yet.") -> None:
        super().__init__(text)


class SignIn(RoleModel):
    """What a browser may send: the name of one demo account. A role or a tenant is refused."""

    account: str = Field(pattern=r"^demo-[a-z]{3,20}$")


class Claims(RoleModel):
    iss: Literal["hydroshield"]
    sub: str
    role: RoleId
    tenant: TenantId
    sid: str = Field(pattern=r"^[0-9a-f]{32}$")
    iat: int
    exp: int

    @model_validator(mode="after")
    def limits(self):
        if ACCOUNTS.get(self.sub) is not self.role:
            raise ValueError("The role must be the one of this account.")
        if not 0 < self.exp - self.iat <= ACCESS_SECONDS:
            raise ValueError("An access token is short-lived.")
        return self


class Session(RoleModel):
    """Kept on the server. Only a fingerprint of the refresh token is kept."""

    account: str
    token_sha256: str
    before_sha256: str | None = None
    changed: int
    started: int
    round: int


class Grant(NamedTuple):
    claims: Claims
    access: str
    refresh: str | None  # None keeps the cookie that the browser already has.


def hosted() -> bool:
    """True when other people can reach this service."""
    return bool(os.getenv("VERCEL") or os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("HYDROSHIELD_AGENT_KEY_MODE") == "header")


def signing_secret() -> str | None:
    """A public site needs HYDROSHIELD_JWT_SECRET. Without it nobody can sign in there. A local start makes its own."""
    value = os.getenv("HYDROSHIELD_JWT_SECRET", "").strip()
    if len(value) >= MIN_SECRET:
        return value
    if value:
        LOG.error(json.dumps({"event": "signing_secret_too_short"}))
    return None if hosted() or value else _LOCAL_SECRET


class Signer:
    """Write and check access tokens. Every service of one site uses the same secret."""

    def __init__(self, tenant: str, secret: str | None, now: Callable[[], float] = time) -> None:
        self.tenant, self._secret, self._now = tenant, secret, now

    @property
    def ready(self) -> bool:
        return self._secret is not None

    def write(self, account: str, sid: str) -> tuple[Claims, str]:
        if self._secret is None:
            raise SignInOff
        now = int(self._now())
        claims = Claims(iss=ISSUER, sub=account, role=ACCOUNTS[account], tenant=self.tenant, sid=sid, iat=now, exp=now + ACCESS_SECONDS)
        return claims, jwt.encode(claims.model_dump(mode="json"), self._secret, algorithm=ALGORITHM)

    def read(self, token: str | None) -> Claims | None:
        """The claims of a valid token of this tenant. Anything else counts as signed out."""
        if not token or self._secret is None or len(token) > 2000:
            return None
        try:
            found = jwt.decode(token, self._secret, algorithms=[ALGORITHM], options={"verify_exp": False, "verify_iat": False})
            claims = Claims.model_validate_json(json.dumps(found))
        except (jwt.InvalidTokenError, ValidationError, ValueError):
            return None
        now = self._now()
        return claims if claims.tenant == self.tenant and claims.iat - 60 <= now < claims.exp else None

    def role(self, token: str | None) -> RoleId:
        claims = self.read(token)
        return claims.role if claims else RoleId.EVERYONE

    def table(self, token: str | None) -> RoleMatrix:
        """The permission table, with the role and end time of this token."""
        claims = self.read(token)
        return matrix(claims.role if claims else RoleId.EVERYONE, self.tenant, sign_in=self.ready, ends_at=claims.exp if claims else None,
                      ends_others=bool(claims) and claims.role is RoleId.SUPERVISOR and not hosted())


class MemoryKeys:
    """Named values with an end time, in this process."""

    errors: tuple[type[Exception], ...] = ()

    def __init__(self, now: Callable[[], float] = time) -> None:
        self._now, self._lock, self._items = now, Lock(), {}

    def get(self, name: str) -> str | None:
        with self._lock:
            return self._get(name)

    def _get(self, name: str) -> str | None:
        value, ends = self._items.get(name, (None, 0))
        return value if ends > self._now() else None

    def change(self, name: str, work: Callable[[str | None], tuple[str | None, int, Any]]) -> Any:
        """Replace one value in one step. `work` returns the new value, its seconds and an answer. None removes it."""
        with self._lock:
            value, seconds, answer = work(self._get(name))
            self._items = {key: item for key, item in self._items.items() if item[1] > self._now() and key != name}
            while len(self._items) >= MAX_LOCAL:
                self._items.pop(next(iter(self._items)))
            if value is not None:
                self._items[name] = (value, self._now() + seconds)
            return answer


class RedisKeys:
    """The same, shared by every copy of a hosted service."""

    def __init__(self, client: Any, errors: tuple[type[Exception], ...]) -> None:
        self._client, self.errors = client, errors

    @staticmethod
    def _text(value: bytes | str | None) -> str | None:
        return value.decode() if isinstance(value, bytes) else value

    def get(self, name: str) -> str | None:
        return self._text(self._client.get(name))

    def change(self, name: str, work: Callable[[str | None], tuple[str | None, int, Any]]) -> Any:
        def step(pipe: Any) -> Any:
            value, seconds, answer = work(self._text(pipe.get(name)))
            pipe.multi()
            if value is None:
                pipe.delete(name)
            else:
                pipe.set(name, value, ex=max(1, seconds))
            return answer
        return self._client.transaction(step, name, value_from_callable=True)  # Starts again when another copy was faster.


def open_keys() -> MemoryKeys | RedisKeys:
    """Redis on a public site that has one. Otherwise this process."""
    from . import cluster
    if cluster.enabled():
        from redis import RedisError
        return RedisKeys(cluster.cache(), (RedisError, OSError))
    url = redis_address() if hosted() else None
    if not url or problem(url):
        return MemoryKeys()
    return RedisKeys(*connect(url, 2))


def _mark(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class Sessions:
    """Sign in, renew, sign out, and sign everyone out."""

    def __init__(self, signer: Signer, keys: MemoryKeys | RedisKeys | None = None, now: Callable[[], float] = time) -> None:
        self.signer, self._keys, self._now = signer, keys or MemoryKeys(now), now
        self._space = f"hydroshield:{signer.tenant}"

    def _round(self) -> int:
        """Goes up by one when a supervisor signs everyone out. A session of an earlier round has ended."""
        return int(self._keys.get(f"{self._space}:round") or 0)

    def _safe(self, work: Callable[[], Any]) -> Any:
        try:
            return work()
        except self._keys.errors as error:
            LOG.error(json.dumps({"event": "session_store_error", "type": type(error).__name__}))
            raise SignInOff("Sign-in does not answer at the moment. Try again in a minute.") from None

    def read(self, name: str) -> str | None:
        """A small value that is kept beside the sessions of this tenant."""
        return self._safe(lambda: self._keys.get(f"{self._space}:{name}"))

    def keep(self, name: str, value: str | None, seconds: int) -> None:
        self._safe(lambda: self._keys.change(f"{self._space}:{name}", lambda _: (value, seconds, None)))

    def active(self, claims: Claims) -> bool:
        def check():
            raw = self._keys.get(f"{self._space}:session:{claims.sid}")
            if not raw:
                return False
            session = Session.model_validate_json(raw)
            return session.account == claims.sub and session.round == self._round()
        return self._safe(check)

    def sign_in(self, account: str) -> Grant:
        if account not in ACCOUNTS:
            raise KeyError(account)
        sid, secret, now = secrets.token_hex(16), secrets.token_urlsafe(32), int(self._now())
        claims, access = self.signer.write(account, sid)

        def save() -> None:
            session = Session(account=account, token_sha256=_mark(secret), changed=now, started=now, round=self._round())
            self._keys.change(f"{self._space}:session:{sid}", lambda _: (session.model_dump_json(), IDLE_SECONDS, None))
        self._safe(save)
        return Grant(claims, access, f"{sid}.{secret}")

    def renew(self, cookie: str) -> Grant:
        """Give the next access token and replace the refresh token. An old refresh token ends the session, because it may be stolen."""
        form = COOKIE_FORM.fullmatch(cookie)
        if not form:
            raise SessionEnded
        sid, secret = form.groups()
        following, now = secrets.token_urlsafe(32), int(self._now())

        def work(text: str | None, current: int) -> tuple[str | None, int, tuple[str, bool] | None]:
            try:
                session = Session.model_validate_json(text or "")
            except ValidationError:
                return None, 0, None
            left = session.started + MAX_SECONDS - now
            if left <= 0 or session.round != current or session.account not in ACCOUNTS:
                return None, 0, None
            if hmac.compare_digest(session.token_sha256, _mark(secret)):
                changed = session.model_copy(update={"token_sha256": _mark(following), "before_sha256": session.token_sha256, "changed": now})
                return changed.model_dump_json(), min(IDLE_SECONDS, left), (session.account, True)
            if session.before_sha256 and hmac.compare_digest(session.before_sha256, _mark(secret)) and now - session.changed <= GRACE_SECONDS:
                return text, min(IDLE_SECONDS, left), (session.account, False)
            return None, 0, None

        def change() -> tuple[str, bool] | None:
            current = self._round()
            return self._keys.change(f"{self._space}:session:{sid}", lambda text: work(text, current))
        if not (found := self._safe(change)):
            raise SessionEnded
        claims, access = self.signer.write(found[0], sid)
        return Grant(claims, access, f"{sid}.{following}" if found[1] else None)

    def sign_out(self, cookie: str | None) -> None:
        if cookie and (form := COOKIE_FORM.fullmatch(cookie)):
            sid, secret = form.groups()

            def work(text: str | None) -> tuple[str | None, int, None]:
                """Only someone who holds the token may end the session."""
                ours = text and _mark(secret) in (Session.model_validate_json(text).token_sha256, Session.model_validate_json(text).before_sha256)
                return (None, 0, None) if ours or not text else (text, IDLE_SECONDS, None)
            self._safe(lambda: self._keys.change(f"{self._space}:session:{sid}", work))

    def sign_out_all(self) -> None:
        self._safe(lambda: self._keys.change(f"{self._space}:round", lambda text: (str(int(text or 0) + 1), MAX_SECONDS + IDLE_SECONDS, None)))
