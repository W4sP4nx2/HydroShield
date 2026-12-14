"""Stage a fixed, labelled GEOID-Flood held-out sample by publisher byte ranges."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from time import sleep
from urllib.request import Request, urlopen

import pandas as pd


REVISION = "5952ee373f64fdb2a8f45705d78e78d44a62afcd"
DATASET = "https://huggingface.co/datasets/links-ads/geoid-flood"
RESOLVE = f"{DATASET}/resolve/{REVISION}"
TREE = "geoid-flood-heldout"
CATALOG = f"{TREE}/tile_catalog.parquet"
INDEX = "shard_index.json.gz"
SOURCE_HASHES = {
    CATALOG: "9b531b90ca534d30ed07d5d6c0d1b85133e7f8228c7c67c87c0635a955bca165",
    INDEX: "4863f2fa62179035908df2362d90437acbccb1fc97856ea5f1febe735fb29bb3",
}
TILES_PER_EVENT = 4
MAX_INVALID_FRACTION = 0.20
ROLES = {"s1rtc_pre", "s1rtc_post", "label", "validity"}
LAYERS = {"s1rtc", "label", "validity"}


@dataclass(frozen=True)
class Member:
    path: str
    shard: str
    offset: int
    size: int
    sha256: str


def verified_file(path: Path, digest: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"file SHA-256 differs from the pinned publisher index: {path.name}")
    return data


def select_tiles(catalog: bytes) -> tuple[dict[str, dict], list[str]]:
    frame = pd.read_parquet(BytesIO(catalog))
    known_events = set(frame["event_id"])
    heldout = frame.loc[
        frame["is_valid"].eq(True) & frame["split"].eq("test")
        & frame["invalid_pixel_frac"].between(0, MAX_INVALID_FRACTION)
    ].copy()
    heldout["key"] = heldout[["event_id", "tile_id", "bbox_id"]].astype(str).agg("-".join, axis=1)
    if heldout["key"].duplicated().any():
        raise ValueError("the held-out catalogue has duplicate eligible tile IDs")
    heldout["order"] = heldout["key"].map(lambda value: sha256(value.encode()).hexdigest())
    selected = {}
    for event, group in heldout.groupby("event_id", sort=True):
        if len(group) >= TILES_PER_EVENT:
            for tile in group.sort_values(["order", "key"]).head(TILES_PER_EVENT).itertuples():
                selected[tile.key] = {
                    "event_id": event, "countries": tile.countries, "utm_crs": tile.utm_crs,
                    "event_time": tile.event_time, "delineation_time_post": tile.delineation_time_post,
                    "s1_pre_products": list(tile.s1_pre_products), "s1_post_products": list(tile.s1_post_products),
                }
    return selected, sorted(known_events - {tile["event_id"] for tile in selected.values()})


def find_members(index_data: bytes, tiles: set[str]) -> dict[str, dict[str, Member]]:
    index = json.loads(gzip.decompress(index_data))
    result: dict[str, dict[str, Member]] = {tile: {} for tile in tiles}
    for shard in index["shards"]:
        directory = shard["path"].split("/")
        if directory[:3] != [TREE, "shards", "test"] or directory[3] not in LAYERS:
            continue
        layer = directory[3]
        for path, (offset, size, digest) in zip(shard["members"], shard["member_index"], strict=True):
            relative = PurePosixPath(path)
            tile, _, tag = relative.stem.partition("_")
            if tile not in tiles:
                continue
            if ".." in relative.parts or relative.is_absolute() or relative.as_posix() != path:
                raise ValueError(f"invalid pinned publisher member path: {path}")
            role = "_".join(tag.split("_")[:2]) if layer == "s1rtc" else layer
            if role not in ROLES or role in result[tile]:
                raise ValueError(f"unexpected or duplicate {role} member for {tile}")
            result[tile][role] = Member(path, shard["path"], offset, size, digest)
    if any(set(members) != ROLES for members in result.values()):
        raise ValueError("the selected tiles lack a unique pre/post image, label or validity mask")
    return result


def fetch_range(member: Member) -> bytes:
    last = member.offset + member.size - 1
    request = Request(
        f"{RESOLVE}/{member.shard}?r={member.offset}",
        headers={"Range": f"bytes={member.offset}-{last}", "Accept-Encoding": "identity"},
    )
    with urlopen(request, timeout=35) as stream:
        expected_range = f"bytes {member.offset}-{last}/"
        if stream.status != 206 or not stream.headers.get("Content-Range", "").startswith(expected_range):
            raise ValueError(f"publisher did not return the exact range for {member.path}")
        data = stream.read(member.size + 1)
    if len(data) != member.size or sha256(data).hexdigest() != member.sha256:
        raise ValueError(f"raster content differs from the pinned member index: {member.path}")
    return data


def put_member(root: Path, member: Member) -> None:
    target = root / "rasters" / member.path
    if target.exists():
        verified_file(target, member.sha256)
        return
    for attempt in range(3):
        try:
            data = fetch_range(member)
            break
        except (TimeoutError, OSError):
            if attempt == 2:
                raise
            sleep(2 ** attempt)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as output:
        staged = Path(output.name)
        output.write(data)
    try:
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)


def stage(root: Path, metadata: Path, workers: int) -> None:
    catalog = verified_file(metadata / Path(CATALOG).name, SOURCE_HASHES[CATALOG])
    index = verified_file(metadata / INDEX, SOURCE_HASHES[INDEX])
    tiles, excluded_events = select_tiles(catalog)
    if not tiles:
        raise ValueError("no held-out activations meet the fixed catalogue coverage")
    members = find_members(index, set(tiles))
    total = sum(asset.size for group in members.values() for asset in group.values())
    print(f"Staging {len(tiles)} publisher tiles ({total / 1_000_000:.1f} MB).", flush=True)
    root.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = [pool.submit(put_member, root, asset) for assets in members.values() for asset in assets.values()]
        for task in tasks:
            task.result()
    for name, data in ((Path(CATALOG).name, catalog), (INDEX, index)):
        (root / name).write_bytes(data)
    report = {
        "schema_version": 1, "dataset": DATASET, "revision": REVISION, "license": "CC-BY-4.0",
        "publisher_metadata_sha256": SOURCE_HASHES,
        "excluded_events_below_catalogue_coverage": excluded_events,
        "tiles": {tile: {**item, "assets": {role: asdict(member) for role, member in members[tile].items()}}
                  for tile, item in tiles.items()},
    }
    (root / "inputs.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata-dir", type=Path, required=True, help="Pinned catalogue and shard index directory")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    stage(args.output, args.metadata_dir, args.workers)


if __name__ == "__main__":
    main()
