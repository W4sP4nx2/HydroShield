"""Recompute each public base-to-place distance in the Linux image before shipping."""

from pathlib import Path
import json
import subprocess


def check(manifest: Path) -> None:
    regions = json.loads(manifest.read_bytes())["regions"]
    if set(regions) != {"br", "th", "bkk"}:
        raise ValueError("Incomplete atlas")
    for data in regions.values():
        for base in data["bases"]:
            pairs = [" ".join(map(str, base["ll"] + site["ll"])) for site in data["sites"]]
            lines = subprocess.check_output(
                ["hs-distance"], input="\n".join(pairs), text=True
            ).splitlines()
            if [list(map(int, line.split())) for line in lines] != base["legs"]:
                raise ValueError("Distance mismatch")


if __name__ == "__main__":
    (atlas,) = Path("public/assets").glob("public-atlas.*.json")
    check(atlas)
