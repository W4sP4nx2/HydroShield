"""Geometry for the regional atlas. Map outlines do not represent current flooding."""

import json
from pathlib import Path
from scripts.regional_inputs import pixel

SOURCES = {
    "coast": "ne_50m_coastline",
    "river": "ne_10m_rivers_lake_centerlines",
    "lake": "ne_50m_lakes",
}
LOCAL_RIVERS = {
    "Ping",
    "Nan",
    "Yom",
    "Chao Phraya",
    "Wang",
    "Mae Klong",
    "Tha Chin",
    "Mun",
    "Chi",
}


def generalize(line):
    """Thin the broad globe view only. Retain endpoints and short Thai rivers."""
    result = []
    for x, y in line:
        if not result or abs(x - result[-2]) + abs(y - result[-1]) > 0.28:
            result.extend((round(x, 3), round(y, 3)))
    last = [round(x, 3), round(y, 3)]
    if last != result[-2:]:
        result.extend(last)
    return result


def globe_layers(folder: Path):
    layers = {}
    for key, source in SOURCES.items():
        doc = json.loads((folder / (source + ".json")).read_bytes())
        lines = []
        for feature in doc["features"]:
            props = feature["properties"]
            if (
                key == "river"
                and props["scalerank"] > 4
                and props.get("name") not in LOCAL_RIVERS
            ):
                continue
            if key == "lake" and props["scalerank"] > 2:
                continue
            geometry = feature["geometry"]
            coords = geometry["coordinates"]
            for line in [coords] if geometry["type"] == "LineString" else coords:
                points = generalize(line)
                if len(points) >= 6:
                    lines.append(points)
        layers[key] = lines
    return layers


def ocean(coast, bottom):
    """The Gulf shore in this extract runs west to east, with water to its south.
    Never infer a connection across a break in the source waterline.
    """
    segments = {tuple(line[:2]): line for line in coast}
    starts = set(segments) - {tuple(line[-2:]) for line in coast}
    if len(starts) != 1 or len(segments) != len(coast):
        raise ValueError("Expected one continuous Gulf shoreline")
    chain = segments.pop(starts.pop()).copy()
    while segments:
        line = segments.pop(tuple(chain[-2:]), None)
        if not line:
            raise ValueError("Gap in Gulf shoreline")
        chain.extend(line[2:])
    if chain[-2] <= chain[0] or max(chain[1::2]) >= bottom:
        raise ValueError("Check Gulf shoreline extent")
    return [chain + [chain[-2], bottom, chain[0], bottom, chain[0], chain[1]]]


def names(doc, origin):
    """Anchor labels on sampled vertices of named rivers and canals."""
    places = {}
    for e in doc["elements"]:
        tags = e["tags"]
        kind = tags.get("waterway")
        if e["type"] != "way" or kind not in {"river", "canal"}:
            continue
        name = tags.get("name:en") or tags.get("name")
        if not name:
            continue
        name = {"แม่น้ำเจ้าพระยา": "Chao Phraya River", "แม่น้ำปิง": "Ping River"}.get(
            name, name
        )
        main = name in {"Chao Phraya River", "Ping River", "Rio Itajaí-Açu"}
        for point in e["geometry"][::4]:
            x, y = pixel(point["lon"], point["lat"])
            x, y = round(x - origin[0]), round(y - origin[1])
            key = (main, x // (55 if main else 110), y // (55 if main else 110))
            places.setdefault(key, [name, x, y, "main" if main else kind])
    return sorted(places.values(), key=lambda p: p[-1] != "main")
