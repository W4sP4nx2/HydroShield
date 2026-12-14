"""Read the pinned HydroLAKES v1 geometry/attribute pair without extracting a ZIP."""

import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile

URL = "https://data.hydrosheds.org/file/hydrolakes/HydroLAKES_polys_v10_shp.zip"
PIN = "9ef63498569dd7ccd0b8d8852da026e009a75f42d293f00e483f3b9fcfe8e1f9"
STEM = "HydroLAKES_polys_v10_shp/HydroLAKES_polys_v10."
TOTAL = 1427688


def walk(z):
    with z.open(STEM + "dbf") as db, z.open(STEM + "shp") as shp:
        n, offset, width = struct.unpack_from("<IHH", db.read(32), 4)
        if (n, offset, width) != (TOTAL, 705, 264):
            raise ValueError("Unexpected DBF schema")
        db.read(offset - 32)
        if struct.unpack_from("<I", shp.read(100), 32)[0] != 5:
            raise ValueError("Unexpected shape")
        seen = bytearray(n + 1)
        for i in range(1, n + 1):
            record = db.read(width)
            key = int(record[1:10])
            if not (0 < key <= n and not seen[key] and record[0] == 32):
                raise ValueError("Bad ID or deleted record")
            seen[key] = 1
            country = record[50:85].decode("cp1252").strip()
            area = float(record[118:131])
            length = float(record[131:144])
            rid, size = struct.unpack(">ii", shp.read(8))
            typ, w, s, e, north, parts, pts = struct.unpack("<i4dii", shp.read(44))
            if not (
                rid == i
                and typ == 5
                and 0 < parts
                and pts >= 4 * parts
                and 44 + 4 * parts + 16 * pts == 2 * size
                and -181 <= w < e <= 181
                and -90 <= s < north <= 90
                and country
                and area > 0
                and length > 0
            ):
                raise ValueError((rid, key, country, w, s, e, north, area, length))
            if len(shp.read(2 * size - 44)) != 2 * size - 44:
                raise ValueError("Truncated shape")
            yield [key, country, area, length, w, s, e, north]
        if shp.read(1) or db.read() not in (b"", b"\x1a"):
            raise ValueError("Unexpected trailing records")


def run(archive, inventory, out):
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != PIN:
            raise ValueError("Archive drift")
    counts = Counter()
    samples = {}
    out.mkdir(parents=True, exist_ok=True)
    columns = [
        "hylak_id",
        "country_label",
        "area_km2",
        "shore_km",
        "west",
        "south",
        "east",
        "north",
    ]
    with (
        ZipFile(archive) as z,
        gzip.open(inventory, "xt", newline="", compresslevel=1) as gz,
    ):
        writer = csv.writer(gz)
        writer.writerow(columns)
        for row in walk(z):
            writer.writerow(row)
            key, country, area = row[:3]
            group = (
                "under_1" if area < 1 else ("1_to_under_10" if area < 10 else "10_plus")
            )
            counts[country, group] += 1
            rank = hashlib.sha256(f"42/{key}".encode()).digest()
            if (country, group) not in samples or rank < samples[country, group][0]:
                samples[country, group] = (rank, row)
    countries = sorted({c for c, g in counts})
    with (out / "country_counts.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        groups = ["under_1", "1_to_under_10", "10_plus"]
        writer.writerow(["country_label", "outlines", *groups])
        for c in countries:
            numbers = [counts[c, g] for g in groups]
            writer.writerow([c, sum(numbers), *numbers])
    with (out / "sampling_candidates.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(columns + ["area_group", "use"])
        for c, g in sorted(samples):
            writer.writerow(samples[c, g][1] + [g, "sampling_only"])
    report = dict(
        source=URL,
        sha256=PIN,
        outlines=sum(counts.values()),
        country_labels=len(countries),
        candidates=len(samples),
        verified_dated_labels=0,
        training_eligible=False,
    )
    (out / "inventory.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "inventory", "out"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
