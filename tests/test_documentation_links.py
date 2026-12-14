from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlparse

import json
import re


ROOT = Path(__file__).parents[1]
INLINE_LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def _markdown_sources() -> list[tuple[Path, str]]:
    sources = [
        (path, path.read_text(encoding="utf-8"))
        for path in sorted(
            [
                *ROOT.glob("*.md"),
                *(ROOT / "docs").rglob("*.md"),
                ROOT / "cites/README.md",
                ROOT / "frontend/terminal/README.md",
            ]
        )
    ]
    for path in sorted((ROOT / "docs" / "notebooks").glob("*.ipynb")):
        notebook = json.loads(path.read_text(encoding="utf-8"))
        markdown = "\n".join(
            "".join(cell.get("source", []))
            for cell in notebook["cells"]
            if cell.get("cell_type") == "markdown"
        )
        sources.append((path, markdown))
    return sources


def _local_targets(markdown: str) -> list[tuple[int, str]]:
    targets: list[tuple[int, str]] = []
    inside_fence = False
    for line_number, line in enumerate(markdown.splitlines(), start=1):
        if line.lstrip().startswith("```"):
            inside_fence = not inside_fence
            continue
        if inside_fence:
            continue
        for raw_target in INLINE_LINK.findall(line):
            value = raw_target.strip()
            if value.startswith("<") and ">" in value:
                target = value[1 : value.index(">")]
            else:
                target = value.split(maxsplit=1)[0]
            parsed = urlparse(target)
            if not target or parsed.scheme or target.startswith(("#", "/")):
                continue
            local_path = unquote(target.split("#", maxsplit=1)[0])
            if local_path:
                targets.append((line_number, local_path))
    return targets


def test_local_documentation_links_resolve() -> None:
    broken: list[str] = []
    for source_path, markdown in _markdown_sources():
        for line_number, target in _local_targets(markdown):
            resolved = (source_path.parent / target).resolve()
            if not resolved.exists():
                broken.append(f"{source_path.relative_to(ROOT)}:{line_number} -> {target}")
    assert not broken, "broken local documentation links:\n" + "\n".join(broken)
