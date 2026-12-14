"""Retrieve checksummed public optical chips, locally and without credentials."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from hashlib import md5, sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

META = {
    "s2list.json": "dd01b5c44fa984cd910d122d9abb5ae2a1d2c3fcbe77d66c03967a7ae757f7f9",
    "masklist.json": "70a81216e47bc52b5ca039e725c37e4717409ca1e269b87772915531dc882474",
    "events.geojson": "29790ad85135d03ebc73af1e582907901e43c3aa411b6f571a8a32ac7f1db536",
    "sen-readme.md": "ecac99942ca1a6404f651fd28fc05e6074e8a1a82b5a141d86827c968b52c1f9",
}
EVENTS = {
    "India": ("2016/08/12", "train", 68),
    "Pakistan": ("2017/06/28", "train", 28),
    "Paraguay": ("2018/10/31", "validation", 67),
    "USA": ("2019/05/22", "test", 69),
}
BASE = "https://storage.googleapis.com/sen1floods11/"
PREFIX = "https://storage.googleapis.com/storage/v1/b/sen1floods11/o?prefix=v1.1%2Fdata%2Fflood_events%2FHandLabeled%2F"
FIELDS = "%2F&fields=items(name,size,md5Hash,generation),nextPageToken"
URLS = {
    "s2list.json": PREFIX + "S2Hand" + FIELDS, "masklist.json": PREFIX + "LabelHand" + FIELDS,
    "events.geojson": BASE + "v1.1/Sen1Floods11_Metadata.geojson",
    "sen-readme.md": "https://raw.githubusercontent.com/cloudtostreet/Sen1Floods11/master/README.md",
}


def validate(path, item):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular file")
    if isinstance(item, str):
        valid = sha256(path.read_bytes()).hexdigest() == item
    else:
        valid = (path.stat().st_size == int(item["size"]) and
                 md5(path.read_bytes()).digest() == base64.b64decode(item["md5Hash"]))
    if not valid:
        raise ValueError(f"Source checksum mismatch for {path.name}")


def inventory(root):
    for name, pin in META.items():
        validate(root / name, pin)
    locations = {f["properties"]["location"]: f["properties"]
                 for f in json.loads((root / "events.geojson").read_bytes())["features"]}
    pairs = {}
    for layer, source in (("S2Hand", "s2list.json"), ("LabelHand", "masklist.json")):
        listing = json.loads((root / source).read_bytes())
        if "nextPageToken" in listing:
            raise ValueError("Truncated listing")
        for item in listing["items"]:
            name = Path(item["name"]).name
            match = re.fullmatch(r"(India|Pakistan|Paraguay|USA)_(\d+)_" + layer + ".tif", name)
            if not match:
                continue
            key = "_".join(match.groups())
            if item["name"] != "v1.1/data/flood_events/HandLabeled/" + layer + "/" + name:
                raise ValueError("Unexpected asset path")
            row = pairs.setdefault(key, {})
            if layer in row:
                raise ValueError("Duplicate asset")
            row[layer] = item
    for country, (day, split, n) in EVENTS.items():
        if not (day == locations[country]["s1_date"] == locations[country]["s2_date"]
                and sum(k.startswith(country + "_") for k in pairs) == n):
            raise ValueError("Unexpected event dates or counts")
    if any(set(row) != {"S2Hand", "LabelHand"} for row in pairs.values()):
        raise ValueError("Incomplete pair")
    return pairs


def fetch(root, name, url, item):
    path = root / name
    if path.exists():
        validate(path, item)
        return
    with tempfile.TemporaryDirectory(dir=root) as temp:
        part = Path(temp) / "asset"
        for attempt in range(4):
            target = url if isinstance(item, str) or not attempt % 2 else url + "?generation=" + item["generation"]
            res = subprocess.run(["curl", "-q", "--fail", "-sS", "--proto", "=https", "--max-time", "65",
                                  "--max-filesize", "11000000", "-o", str(part), target])
            if res.returncode == 0:
                validate(part, item)
                path.hardlink_to(part)
                return
            time.sleep(2 ** attempt)
    raise RuntimeError(name)


def main(root):
    root.mkdir(parents=True, exist_ok=True)
    for name, url in URLS.items():
        fetch(root, name, url, META[name])
    pairs = inventory(root)
    selected = [item for row in pairs.values() for item in row.values()]
    print("Fetching", len(selected), "files", sum(int(i["size"]) for i in selected), "bytes", flush=True)
    failed = []

    def get(item):
        name = Path(item["name"]).name
        try:
            fetch(root, name, BASE + item["name"], item)
        except (OSError, RuntimeError, ValueError) as exc:
            failed.append(str(exc))
    with ThreadPoolExecutor(max_workers=5) as pool:
        for i, _ in enumerate(pool.map(get, selected), 1):
            if i % 25 == 0:
                print(i, len(failed), flush=True)
    if failed:
        raise RuntimeError(failed)
    print("All downloads verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    main(parser.parse_args().folder)
