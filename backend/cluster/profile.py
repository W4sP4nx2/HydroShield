"""Private credentials and a single owner for each local Docker Compose project."""
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import re
import secrets
import stat

from cryptography.fernet import Fernet

KEYS = ("HS_DB_PASSWORD", "HS_CACHE_PASSWORD", "HYDROSHIELD_JWT_SECRET",
        "HYDROSHIELD_ROUTING_KEY", "HYDROSHIELD_PROXY_KEY", "HYDROSHIELD_APPROVAL_HMAC_KEY")
MCP = "HYDROSHIELD_MCP_KEY"


class ProfileError(RuntimeError):
    pass


@contextmanager
def locked(folder: Path):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = folder.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise ProfileError("Use a private local profile directory with mode 0700.")
    fd = os.open(folder / "launcher.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ProfileError("Another launcher already owns this local profile.") from None
        yield


def _write(path, content):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())


def _read(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 4096):
        raise ProfileError("Local profile files must be private regular files with mode 0600.")
    try:
        return path.read_text(encoding="ascii")
    except UnicodeError:
        raise ProfileError("Unreadable local profile. Restore its original files.") from None


def credentials(folder: Path, volumes: set[str]):
    """Load only our own generated dotenv format. Never substitute ambient variables."""
    path, marker = folder / ".env", folder / "initialized"
    required = {folder.name + suffix for suffix in ("_records", "_sessions")}
    existing = required.intersection(volumes)
    ready = marker.exists()
    if (ready or existing) and existing != required:
        raise ProfileError("A local Docker volume is missing. Restore both volumes before starting.")
    if not path.exists():
        if ready or existing:
            raise ProfileError("Restore the matching local profile .env before starting.")
        values = {key: secrets.token_urlsafe(48) for key in KEYS}
        values[MCP] = Fernet.generate_key().decode("ascii")
        _write(path, "".join(f"{key}={value}\n" for key, value in values.items()))

    raw = _read(path)
    lines = raw.splitlines()
    values = dict(line.partition("=")[::2] for line in lines)
    if (len(lines) != len(KEYS) + 1 or set(values) != {*KEYS, MCP}
            or any(not re.fullmatch(r"[A-Za-z0-9_-]{64}", values[k]) for k in KEYS)
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}=", values[MCP])):
        raise ProfileError("Invalid local profile. Restore the original generated .env.")
    digest = sha256(raw.encode("ascii")).hexdigest()
    if ready and _read(marker) != digest:
        raise ProfileError("The local credentials changed. Restore the original generated .env.")
    return values, digest


def initialized(folder, digest):
    marker = folder / "initialized"
    if not marker.exists():
        _write(marker, digest)
