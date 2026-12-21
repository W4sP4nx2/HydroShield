"""Recover missing local HTML views from the saved pinned evidence. No model runs or approvals."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hydroshield.cli.local_evidence_view import render as comparison  # noqa: E402
from hydroshield.pipelines.local_review_page import render as handoff  # noqa: E402


def render_handoff(public: Path) -> str:
    raw = (public / "evidence.json").read_bytes()
    packet = json.loads(raw)
    if packet["review"] != "PENDING_HUMAN_REVIEW" or packet["approval"] is not None:
        raise ValueError("Expected a pending public rehearsal")
    files = packet["files"]
    if not {"camera.png", "blumenau.png", "Bolivia.png", "Ghana.png"} <= files.keys():
        raise ValueError("Missing image inventory")
    for name, expected in files.items():
        item = public / name
        if name != item.name or item.is_symlink() or sha256(item.read_bytes()).hexdigest() != expected:
            raise ValueError("Local evidence file mismatch")
    return handoff(packet, sha256(raw).hexdigest())


def prepare(outputs: Path, data_root: Path) -> None:
    folder = outputs / "Local-review"
    public = folder / "public"
    views = {
        folder / "open.html": comparison(outputs, data_root),
        public / "review.html": render_handoff(public),
    }
    for target, html in views.items():
        if target.is_symlink() or (target.exists() and target.read_bytes() != html.encode()):
            raise FileExistsError(f"Preserving a different {target.name}")
    for target, html in views.items():
        if not target.exists():
            with target.open("x", encoding="utf-8") as handle:
                handle.write(html)
        print("Verified", target.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    args = parser.parse_args()
    prepare(ROOT / "outputs", args.data_root)
