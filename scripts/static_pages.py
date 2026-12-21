"""Turn the one-file dashboard into a small page plus files that a browser can keep.

Usage: python3 scripts/static_pages.py <output folder>/public
Each file name holds a hash of its content, so a changed file gets a new address and an old copy is never reused.
The local demo keeps the one-file page. Case data, sign-ins and records are never written here.
"""

from __future__ import annotations

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "frontend/demo"
PAGE = "HydroShield-product-demo.html"
BLOCK = re.compile(r"<script([^>]*)>(.*?)</script>\n?", re.S)
STYLE = re.compile(r"<style>(.*?)</style>\n?", re.S)
INLINE_CSP = "script-src 'unsafe-inline'; style-src 'unsafe-inline';"
SPLIT_CSP = "script-src 'self'; style-src 'self' 'unsafe-inline';"  # Some elements still carry a style attribute.
REPLAY = ("turbidity", "timing", "capacity")  # These three pages share controls, so their parts load together.
LATE_DATA = ("ts-data", "timing-data", "capacity-data")
LATE_CODE = ("getElementById('ts-' + name)", "getElementById('timing-' + id)", "getElementById('capacity-' + key)")


class Files:
    def __init__(self, public: Path) -> None:
        self.folder = public / "assets"
        self.folder.mkdir(parents=True)

    def add(self, name: str, kind: str, content: str) -> str:
        data = content.strip().encode("utf-8")
        address = f"{name}.{sha256(data).hexdigest()[:16]}.{kind}"
        (self.folder / address).write_bytes(data)
        return f"/assets/{address}"


def data_script(name: str, text: str) -> str:
    """A content policy that blocks inline code also rules out JSON files as scripts, so this puts the same data block back."""
    return (f"document.body.append(Object.assign(document.createElement('script'), "
            f"{{type: 'application/json', id: {json.dumps(name)}, textContent: {json.dumps(text)}}}));")


def once(page: str, old: str, new: str) -> str:
    if page.count(old) != 1:
        raise ValueError(f"Expected exactly one {old[:60]!r} in the page")
    return page.replace(old, new, 1)


def split(page: str, files: Files, sources: dict[str, str]) -> str:
    """Move each style and script out of the page, in the same order. `sources` names the known scripts by their text."""
    late: dict[str, list[str]] = {"evidence": [], "replay": []}
    ready: list[str] = []
    styles = STYLE.findall(page)
    page = STYLE.sub("", page)
    for number, (attributes, text) in enumerate(BLOCK.findall(page)):
        identity = re.search(r'id="([\w-]+)"', attributes)
        if "application/json" in attributes:
            if identity is None:
                raise ValueError("A data block needs an id")
            address = files.add(identity[1], "js", data_script(identity[1], json.dumps(json.loads(text), separators=(",", ":"))))
            (late["replay"] if identity[1] in LATE_DATA else ready).append(address)
            continue
        if attributes.strip():
            raise ValueError(f"Unsupported script:{attributes}")
        name = sources.get(text.strip(), f"part-{number}")
        address = files.add(name, "js", text)
        target = late["evidence"] if name == "earth-texture" else late["replay"] if any(mark in text for mark in LATE_CODE) else ready
        target.append(address)
    if len(late["evidence"]) != 1 or len(late["replay"]) != 6:
        raise ValueError("The parts that load later have changed. Update scripts/static_pages.py")
    page = BLOCK.sub("", page)
    ready.append(files.add("late-parts", "js", (DEMO / "late-parts.js").read_text(encoding="utf-8")))
    parts = {"evidence": late["evidence"], **dict.fromkeys(REPLAY, late["replay"])}
    plan = json.dumps(parts, separators=(",", ":"))
    head = (f'  <link rel="stylesheet" href="{files.add("dashboard", "css", "".join(styles))}">\n'
            f'  <script type="application/json" id="late-parts">{plan}</script>\n'
            + "".join(f'  <script defer src="{address}"></script>\n' for address in ready))
    return once(once(page, INLINE_CSP, SPLIT_CSP), "</head>", head + "</head>")


def build(public: Path, atlas_inputs: Path | None = None) -> None:
    files = Files(public)
    catalogs = {path.stem: files.add(path.stem, "json", json.dumps(json.loads(path.read_text(encoding="utf-8")), ensure_ascii=False, separators=(",", ":")))
                for path in sorted((DEMO / "i18n").glob("*.json"))}
    note = f"  <meta name=\"hydroshield-catalogs\" content='{json.dumps(catalogs)}'>\n"
    note += '  <meta name="hs-hosted" content="public">\n'
    sources = {path.read_text(encoding="utf-8").strip(): path.stem for path in sorted(DEMO.glob("*.js"))}
    dashboard_note = note
    if atlas_inputs is not None:
        from scripts.public_atlas import publish

        manifest = publish(atlas_inputs, files)
        dashboard_note += f'  <meta name="hs-atlas" content="{manifest}">\n'
    page = split((DEMO / PAGE).read_text(encoding="utf-8"), files, sources)
    (public / "index.html").write_text(once(page, "</head>", dashboard_note + "</head>"), encoding="utf-8")
    intake = (DEMO / "intake-rehearsal.html").read_text(encoding="utf-8")
    for name in re.findall(r"/intake-assets/([\w.-]+)", intake):
        path = DEMO / name
        intake = once(intake, f"/intake-assets/{name}", files.add(path.stem, path.suffix[1:], path.read_text(encoding="utf-8")))
    (public / "intake-rehearsal.html").write_text(once(intake, "</head>", note + "</head>"), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--atlas-inputs", type=Path)
    args = parser.parse_args()
    build(args.public, args.atlas_inputs)
