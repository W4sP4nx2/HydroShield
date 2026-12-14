"""Render the self-contained comparison from the verified public count tables."""

import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path

HASHES = {
    "day_check.csv": "09c2a1724103346ebabc4a7faa701882afa27fb391f2c179ec8deec486310c45",
    "cases.csv": "81e82e880b4993f7a4de166137fadfc157e40fae9fa9aa06843b1e0cd53264c6",
}


def render(folder: Path) -> str:
    rows = []
    for name, digest in HASHES.items():
        raw = (folder / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"Verify the source of {name} before rebuilding")
        rows.append(list(csv.DictReader(io.StringIO(raw.decode("utf-8")))))
    html = Path(__file__).with_name("upstream_brief.html").read_text(encoding="utf-8")
    return html.replace("__DATA__", json.dumps(rows, separators=(",", ":")).replace("<", "\\u003c"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--source", type=Path, default=Path("outputs/Station-replay/upstream/monthly/audit"))
    args = parser.parse_args()
    page = render(args.source)
    with args.destination.open("x", encoding="utf-8") as out:
        out.write(page)
