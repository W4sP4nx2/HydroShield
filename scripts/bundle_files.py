"""Print the project's Python files that the given entry files import, directly or through each other."""

from __future__ import annotations

import ast
import sys
from pathlib import Path


def module_files(name: str, root: Path) -> list[Path]:
    """The module's file and every package above it. Empty for other people's packages."""
    parts = name.split(".")
    base = {"hydroshield": root / "src", "backend": root}.get(parts[0])
    if base is None:
        return []
    found = [base.joinpath(*parts[:size], "__init__.py") for size in range(1, len(parts) + 1)]
    return [path for path in (*found, base.joinpath(*parts).with_suffix(".py")) if path.is_file()]


def imported(path: Path, root: Path) -> set[str]:
    """Every import in the file, also those inside functions."""
    inside = path.relative_to(root / "src" if (root / "src") in path.parents else root).with_suffix("").parts
    package = inside[:-1]
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            above = package[: len(package) - node.level + 1] if node.level else ()
            base = ".".join((*above, *filter(None, [node.module])))
            names.update((base, *(f"{base}.{alias.name}" for alias in node.names)))
    return names


def needed(entries: list[Path], root: Path) -> list[Path]:
    seen: set[Path] = set()
    waiting = [path.resolve() for path in entries]
    while waiting:
        path = waiting.pop()
        for name in imported(path, root):
            # Cluster-only imports are behind an explicit runtime guard. A hosted
            # dashboard refuses to start in that mode, so ship no local workers.
            if name == "backend.cluster" or name.startswith("backend.cluster."):
                continue
            new = set(module_files(name, root)) - seen
            seen |= new
            waiting.extend(new)
    return sorted(path.relative_to(root) for path in seen)


if __name__ == "__main__":
    print("\n".join(map(str, needed([Path(item) for item in sys.argv[1:]], Path(__file__).resolve().parents[1]))))
