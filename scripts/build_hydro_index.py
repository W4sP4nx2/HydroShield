"""Build the search index for the Hydro chat from the water scenarios and the background pages.

Usage: python3 scripts/build_hydro_index.py
Never add model documents, raw data, reviewer records or utility documents to this list.
"""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend/agents/hydro_index.json"
SOURCES = {  # Scenarios are the source of truth. Background gives context on water governance and never supports a case.
    "docs/SCENARIOS.md": "scenario", "docs/sources/WWDR_2003.md": "background", "docs/sources/WWDR_2006.md": "background",
    "docs/sources/UNU_INWEH_WATER_MANAGEMENT.md": "background"}
SIZE, OVERLAP = 900, 120


def plain(text: str) -> str:
    """Drop code, diagrams and link targets. Tables become readable lines."""
    text = re.sub(r"```.*?```|<!--.*?-->|<[^>]+>", " ", text, flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if re.fullmatch(r"\|[\s:|-]+\|", line):
            continue
        if line.startswith("|"):
            line = "- " + ". ".join(cell.strip().rstrip(".") for cell in line.strip("|").split("|") if cell.strip()) + "."
        lines.append(re.sub(r"[*`]+", "", line))
    joined = re.sub(r"(?<!\n)\n(?!\n|[-+] |\d+\. )", " ", "\n".join(lines))  # undo hard-wrapped lines
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{2,}", "\n\n", joined)).strip()


def pieces(text: str) -> list[str]:
    """Split on paragraph, line or sentence ends, with a small overlap."""
    parts, start = [], 0
    while len(text) - start > SIZE:
        window = text[start:start + SIZE]
        cut = max((window.rfind(mark) + len(mark) for mark in ("\n\n", "\n", ". ") if window.rfind(mark) > SIZE // 2),
                  default=window.rfind(" ") + 1 or SIZE)
        parts.append(window[:cut].strip())
        back = text.rfind(" ", start, start + cut - OVERLAP)
        start = back + 1 if back > start else start + cut
    return [*parts, text[start:].strip()]


def build(root: Path = ROOT) -> dict:
    passages = []
    for source, kind in SOURCES.items():
        title, path = source, []
        text = re.sub(r"```.*?```", " ", (root / source).read_text(encoding="utf-8"), flags=re.S)
        for section in re.split(r"(?m)^(?=#{1,6} )", text):
            match = re.match(r"(#{1,6}) (.+)\n?", section)
            if match:
                level, name = len(match[1]), plain(match[2])
                title = name if level == 1 else title
                path = [*[item for item in path if item[0] < level], (level, name)]
            body = plain(section[match.end():] if match else section)
            heading = " > ".join(name for _, name in path) or title
            passages += [{"kind": kind, "source": source, "heading": heading, "text": part, "sha256": sha256(part.encode()).hexdigest()}
                         for part in pieces(body) if len(part) >= 40]
    if any(re.search(r"/Users/|/home/|sk-or-v1-|hf_[A-Za-z0-9]{20}", item["text"]) for item in passages):
        raise SystemExit("A source contains a personal path or a key. Nothing was written.")
    digest = sha256("".join(item["sha256"] for item in passages).encode()).hexdigest()
    return {"label": "HydroShield water scenarios", "revision": digest[:16], "passages": passages}


if __name__ == "__main__":
    result = build()
    OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(result['passages'])} passages from {len(SOURCES)} document(s), revision {result['revision']}")
