from __future__ import annotations

from pathlib import Path

import pytest

from hydroshield.safe_file_read import (
    REDACTION,
    SensitiveFileReadRejected,
    redact_secret_like_content,
    safe_read_text_file,
)


@pytest.mark.parametrize(
    "name",
    ["env", ".env", ".env.local", "service.key", "SERVICE.KEY"],
)
def test_sensitive_filenames_are_rejected_before_read(
    tmp_path: Path, name: str
) -> None:
    target = tmp_path / name
    target.write_text("ordinary text", encoding="utf-8")
    with pytest.raises(SensitiveFileReadRejected, match="filename"):
        safe_read_text_file(target, allowed_roots=(tmp_path,))


def test_api_assignments_and_sk_tokens_are_redacted() -> None:
    source = (
        "OPENAI_API_KEY=secret-openai-value\n"
        "export ANTHROPIC_API_KEY='secret-anthropic-value'\n"
        '{"OPENAI_API_KEY": "json-secret-value"}\n'
        "token sk-example_1234567890 remains forbidden\n"
    )
    redacted, count = redact_secret_like_content(source)
    assert count == 4
    assert redacted.count(REDACTION) == 4
    assert "secret-openai-value" not in redacted
    assert "secret-anthropic-value" not in redacted
    assert "json-secret-value" not in redacted
    assert "sk-example_1234567890" not in redacted


def test_safe_read_returns_typed_redacted_content_without_absolute_path(
    tmp_path: Path,
) -> None:
    target = tmp_path / "evidence.txt"
    target.write_text(
        "OPENAI_API_KEY=private-value\npublic=evidence\n", encoding="utf-8"
    )
    result = safe_read_text_file(target, allowed_roots=(tmp_path,))
    assert result.file_name == "evidence.txt"
    assert result.content == f"OPENAI_API_KEY={REDACTION}\npublic=evidence\n"
    assert result.redaction_count == 1
    assert result.secrets_redacted is True
    assert str(tmp_path) not in result.model_dump_json()


def test_normal_text_is_unchanged(tmp_path: Path) -> None:
    target = tmp_path / "evidence.md"
    target.write_text("Traceable public evidence only.\n", encoding="utf-8")
    result = safe_read_text_file(target, allowed_roots=(tmp_path,))
    assert result.content == "Traceable public evidence only.\n"
    assert result.redaction_count == 0
    assert result.secrets_redacted is False


def test_outside_root_symlink_and_oversized_reads_fail_closed(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()
    external = outside / "evidence.txt"
    external.write_text("public", encoding="utf-8")
    with pytest.raises(SensitiveFileReadRejected, match="outside"):
        safe_read_text_file(external, allowed_roots=(allowed,))

    link = allowed / "linked.txt"
    link.symlink_to(external)
    with pytest.raises(SensitiveFileReadRejected, match="symlink"):
        safe_read_text_file(link, allowed_roots=(allowed,))

    large = allowed / "large.txt"
    large.write_text("12345", encoding="utf-8")
    with pytest.raises(SensitiveFileReadRejected, match="size"):
        safe_read_text_file(large, allowed_roots=(allowed,), max_bytes=4)


def test_allowed_roots_are_mandatory(tmp_path: Path) -> None:
    target = tmp_path / "evidence.txt"
    target.write_text("public", encoding="utf-8")
    with pytest.raises(SensitiveFileReadRejected, match="allowed root"):
        safe_read_text_file(target, allowed_roots=())
