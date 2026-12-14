"""Fail-closed text-file reading for any future agent or MCP adapter.

HydroShield deliberately exposes no generic file-reading MCP tool.  This module
is the mandatory boundary if a bounded adapter later needs to read approved
text evidence: the caller must provide explicit roots, secret-bearing filenames
are rejected before opening, and recognized key material is redacted from the
typed result.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


DEFAULT_MAX_BYTES = 256 * 1024
REDACTION = "[REDACTED]"

_ENV_ASSIGNMENT = re.compile(
    r"(?im)^(?P<prefix>\s*(?:export\s+)?(?:OPENAI_API_KEY|ANTHROPIC_API_KEY)\s*=\s*)"
    r"(?P<quote>['\"]?)(?P<secret>[^\s'\"#]+)(?P=quote)"
)
_JSON_KEY_ASSIGNMENT = re.compile(
    r'(?i)(?P<prefix>["\'](?:OPENAI_API_KEY|ANTHROPIC_API_KEY)["\']\s*:\s*)'
    r'(?P<quote>["\'])(?P<secret>[^"\']+)(?P=quote)'
)
_SK_TOKEN = re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}")


class SensitiveFileReadRejected(ValueError):
    """Raised when a requested file violates the read boundary."""


class SafeTextReadResult(BaseModel):
    """Minimal structured result; absolute filesystem paths are not returned."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    file_name: str = Field(min_length=1, max_length=255)
    content: str
    redaction_count: int = Field(ge=0)
    secrets_redacted: bool
    truncated: Literal[False] = False


def is_sensitive_filename(path: Path) -> bool:
    """Return true for environment and private-key-style filenames."""

    name = path.name.lower()
    return name in {"env", ".env"} or name.startswith(".env.") or name.endswith(".key")


def redact_secret_like_content(text: str) -> tuple[str, int]:
    """Redact supported API-key assignments and standalone ``sk-`` tokens."""

    count = 0

    def replace_assignment(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        quote = match.group("quote")
        return f"{match.group('prefix')}{quote}{REDACTION}{quote}"

    redacted = _ENV_ASSIGNMENT.sub(replace_assignment, text)
    redacted = _JSON_KEY_ASSIGNMENT.sub(replace_assignment, redacted)

    def replace_token(_: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return REDACTION

    redacted = _SK_TOKEN.sub(replace_token, redacted)
    return redacted, count


def safe_read_text_file(
    path: Path,
    *,
    allowed_roots: tuple[Path, ...],
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> SafeTextReadResult:
    """Read approved UTF-8 text while rejecting file and path hazards.

    ``allowed_roots`` is mandatory.  Symlinks are rejected so an approved path
    cannot be swapped to another target after review.  Oversized or non-UTF-8
    files fail rather than returning a partial result that could hide a secret.
    """

    if not allowed_roots:
        raise SensitiveFileReadRejected(
            "at least one explicit allowed root is required"
        )
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    if is_sensitive_filename(path):
        raise SensitiveFileReadRejected(
            "sensitive environment/key filename is forbidden"
        )
    if path.is_symlink():
        raise SensitiveFileReadRejected("symlinked files are forbidden")

    resolved = path.resolve(strict=True)
    roots = tuple(root.resolve(strict=True) for root in allowed_roots)
    if not any(resolved.is_relative_to(root) for root in roots):
        raise SensitiveFileReadRejected("file is outside every explicitly allowed root")
    if not resolved.is_file():
        raise SensitiveFileReadRejected("requested path is not a regular file")
    if resolved.stat().st_size > max_bytes:
        raise SensitiveFileReadRejected("file exceeds the bounded read size")

    try:
        text = resolved.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise SensitiveFileReadRejected("file is not valid UTF-8 text") from exc
    redacted, count = redact_secret_like_content(text)
    return SafeTextReadResult(
        file_name=resolved.name,
        content=redacted,
        redaction_count=count,
        secrets_redacted=count > 0,
    )
