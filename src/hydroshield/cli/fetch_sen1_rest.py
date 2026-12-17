"""Download the hand-labelled Sen1Floods11 images that the first study did not use, with checksums and without credentials."""

from __future__ import annotations

import argparse
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

from hydroshield.cli.fetch_sen1 import BASE, EVENTS, META, fetch, validate

LISTS = ("train", "valid", "test", "bolivia")
KEEP_FREE = 8 * 10**9  # Bytes. Stop rather than fill the disk.
README = """# Sen1Floods11, the remaining hand-labelled images

Sentinel-2 Level-1C images (13 bands, 512 x 512 pixels at 10 m) and hand-made water masks (1 water, 0 no water, -1 no data).
The images from India, Pakistan, Paraguay and the USA are in `data/raw/sen1floods11-optical-v1` and are not repeated here.

Source: https://github.com/cloudtostreet/Sen1Floods11, version 1.1, public bucket `sen1floods11`.

Cite: Bonafilia, D., Tellman, B., Anderson, T., Issenberg, E. 2020. Sen1Floods11: a georeferenced dataset to train and test deep
learning flood algorithms for Sentinel-1. CVPR Workshops 2020, pp. 210-211.

Licence: the publisher's repository has no licence file. Copies of the dataset are described as CC BY 4.0. Confirm the terms with
the publisher before any commercial use. Local research only. Do not redistribute.

Downloaded by `python -m hydroshield.cli.fetch_sen1_rest`. Every file was checked against the publisher's MD5.
"""


def wanted(lists: Path) -> list[dict]:
    """Every image and mask whose event is not already on this computer."""
    items = []
    for name in ("s2list.json", "masklist.json"):
        validate(lists / name, META[name])
        items += [item for item in json.loads((lists / name).read_bytes())["items"]
                  if item["name"].endswith(".tif") and Path(item["name"]).name.split("_")[0] not in EVENTS]
    return items


def main(folder: Path, known: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    items = wanted(known)
    size = sum(int(item["size"]) for item in items)
    if shutil.disk_usage(folder).free - size < KEEP_FREE:
        raise SystemExit("Not enough free disk space.")
    print(f"{len(items)} files, {size / 1e6:.0f} MB")
    for name in LISTS:
        with urlopen(f"{BASE}v1.1/splits/flood_handlabeled/flood_{name}_data.csv", timeout=60) as reply:
            (folder / f"flood_{name}_data.csv").write_bytes(reply.read())
    (folder / "README.md").write_text(README, encoding="utf-8")
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(lambda item: fetch(folder, Path(item["name"]).name, BASE + item["name"], item), items))
    print("All files match the publisher's checksums.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("known", type=Path, help="the folder of the first study, with its two file lists")
    main(**vars(parser.parse_args()))
