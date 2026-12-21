"""Convert an optional local BBBike Bangkok OSM snapshot to the atlas input format.

The runtime and the standard Overpass importer do not require pyosmium.
"""

import json
from pathlib import Path
import sys


def extract(folder: Path):
    import osmium

    source = folder / "Bangkok.osm.pbf"
    features = []

    def inside(location):
        return (
            location.valid()
            and 100.29 <= location.lon <= 100.81
            and 13.47 <= location.lat <= 13.94
        )

    stream = (
        osmium.FileProcessor(source)
        .with_locations()
        .with_filter(osmium.filter.EntityFilter(osmium.osm.NODE | osmium.osm.WAY))
        .with_filter(
            osmium.filter.KeyFilter("place", "waterway", "highway", "water", "natural")
        )
    )
    timestamp = stream.header.get("osmosis_replication_timestamp")
    for item in stream:
        t = item.tags
        if item.is_node():
            if t.get("place") not in {
                "city",
                "town",
                "suburb",
                "district",
                "quarter",
            } or not inside(item.location):
                continue
            geometry = dict(lon=item.location.lon, lat=item.location.lat)
        else:
            if (
                t.get("waterway") not in {"river", "canal"}
                and t.get("highway")
                not in {"motorway", "trunk", "primary", "secondary"}
                and t.get("water")
                not in {"lake", "river", "reservoir", "canal", "pond"}
                and t.get("natural") not in {"coastline", "water"}
            ):
                continue
            points = [n.location for n in item.nodes]
            if not any(map(inside, points)) or not all(p.valid() for p in points):
                continue
            geometry = dict(geometry=[dict(lon=p.lon, lat=p.lat) for p in points])
        keys = ("name", "name:en", "place", "waterway", "highway", "natural", "water")
        features.append(
            dict(
                id=item.id,
                type="node" if item.is_node() else "way",
                tags={key: t[key] for key in keys if key in t},
                **geometry,
            )
        )
    doc = dict(
        osm3s=dict(timestamp_osm_base=timestamp, source="OpenStreetMap via BBBike"),
        elements=features,
    )
    if not timestamp or not features:
        raise ValueError("Incomplete Bangkok snapshot")
    with (folder / "bkk.json").open("x", encoding="utf-8") as output:
        json.dump(doc, output, ensure_ascii=False, separators=(",", ":"))
    print(timestamp, len(features))


if __name__ == "__main__":
    extract(Path(sys.argv[1]))
