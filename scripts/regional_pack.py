"""Make offline regional planning maps. Run from the project root."""

from __future__ import annotations
import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter
from io import BytesIO

from hydroshield.evaluation.blumenau_surface_water import audit
from scripts.regional_inputs import pixel, tiles, retrieve
from scripts.atlas_water import globe_layers, ocean, names

# Public place nodes, never station or utility addresses.
BASES = {
    "br": [535020115, 416646704, 3394724627, 3400804917],
    "th": [178056220, 249531515, 259429700, 255372180],
    "bkk": [1628207792, 6632685016, 7856994545, 7856994549],
}
# The order determines persistent location IDs in local case bookmarks.
TOWNS = {
    "br": [],
    "bkk": [
        1628207792,
        6632685094,
        7856994520,
        384900039,
        6632516682,
        2313566462,
        7856994537,
        7856994545,
        7856994553,
        6632685016,
        6637177662,
        7856994529,
        7856994549,
    ],
    "th": [
        178056220,
        8167514442,
        8167514440,
        8167514436,
        8167514437,
        7359270030,
        247636467,
        1129194720,
        249531515,
        988898450,
        259429700,
        255372180,
        242919474,
    ],
}
CAMPAIGN = "2cfac053a9aa307d2adafdac796fe63d9a0a0ae8ef879aed6d406ac72fc7d341"


def terrain(folder, key):
    """Read Mapzen Terrarium numeric DEM, then shade slopes in a fixed NW light."""
    xs, ys = tiles(key)

    def metres(x, y):
        with Image.open(folder / f"{x}-{y}.png") as tile:
            r, g, b = np.asarray(tile.convert("RGB"), dtype=np.float32).transpose(
                2, 0, 1
            )
            return r * 256 + g + b / 256 - 32768

    h = np.block([[metres(x, y) for x in xs] for y in ys])
    shade = np.zeros_like(h)
    for sigma, weight in ((0.55, 0.53), (2.2, 0.32), (6, 0.15)):
        dy, dx = np.gradient(gaussian_filter(h, sigma))
        shade += weight * (dy + dx) / (14 + np.hypot(dx, dy))
    # The Bangkok floodplain has far less relief than the two hill regions.
    low, span = {"br": (18, 550), "th": (293, 1100), "bkk": (0, 45)}[key]
    elevation = np.clip((h - low) / span, 0, 1) ** 0.64
    contour = (h % 65 < 1.9) & (h > low + 40)
    grain = np.random.default_rng(271).normal(0, 2.2, h.shape).astype("f")
    tint = np.stack(
        [
            base + elevation * rise + shade * light + grain - 6 * contour
            for base, rise, light in [(36, 59, 69), (78, 40, 66), (79, 14, 53)]
        ],
        axis=2,
    )
    stream = BytesIO()
    Image.fromarray(tint.clip(6, 220).astype("uint8")).save(stream, "WEBP", quality=89)
    return "data:image/webp;base64," + base64.b64encode(stream.getvalue()).decode(), [
        xs.start * 256,
        ys.start * 256,
    ]


def country(folder, key):
    doc = json.loads((folder / "countries.json").read_text())
    item = next(
        d
        for d in doc["features"]
        if d["properties"]["NAME"]
        == {"br": "Brazil", "th": "Thailand", "bkk": "Thailand"}[key]
    )
    if item["geometry"]["type"] != "Polygon":
        raise ValueError("Unexpected boundary data")
    return [[round(x, 4), round(y, 4)] for x, y in item["geometry"]["coordinates"][0]]


def stations(source):
    if sha256(source.read_bytes()).hexdigest() != CAMPAIGN:
        raise ValueError("Re-audit the municipal input before rebuilding")
    data = audit(source, Path("configs/public_satellite_context.json"))
    return [
        dict(
            id=str(s["site_number"]),
            name=s["site_id"],
            address=" ".join(s["location"].split(",", 1)[1].split()),
            ll=[round(v, 6) for v in s["coordinates_wgs84"]],
            measures={
                k: s["measurements"].get(k)
                for k in ("pH", "OD_mg_l", "DBO5_mg_l", "IQA___LABB")
            },
        )
        for s in sorted(data["sites"], key=lambda s: s["site_number"])
    ]


def place(node):
    tags = node["tags"]
    return {
        "name": tags.get("name:en") or tags["name"],
        "ll": [node["lon"], node["lat"]],
    }


def vectors(doc, origin):
    """Keep roads and drainage at map scale. Discard source tags and private fields."""
    layers = {
        name: []
        for name in [
            "road",
            "track",
            "creek",
            "canal",
            "river",
            "main",
            "water",
            "coast",
        ]
    }
    for e in doc["elements"]:
        if e["type"] != "way":
            continue
        t = e["tags"]
        if "waterway" in t:
            kind = t["waterway"] if t["waterway"] in {"river", "canal"} else "creek"
            if t.get("name") in ("Rio Itajaí-Açu", "แม่น้ำปิง", "แม่น้ำเจ้าพระยา") or t.get(
                "name:en"
            ) in ("Ping River", "Chao Phraya River"):
                kind = "main"
        elif t.get("natural") == "coastline":
            kind = "coast"
        elif t.get("natural") == "water":
            kind = "water"
        elif "highway" in t:
            kind = "track" if t["highway"] in ("tertiary", "unclassified") else "road"
        else:
            continue
        points = []
        for p in e["geometry"]:
            x, y = pixel(p["lon"], p["lat"])
            pair = [round(x - origin[0], 1), round(y - origin[1], 1)]
            if not points or pair != points[-2:]:
                points.extend(pair)
        if len(points) >= 4 and (kind != "water" or points[:2] == points[-2:]):
            layers[kind].append(points)
    return layers


def chart(exe, bases, sites):
    lines = [" ".join(map(str, b["ll"] + s["ll"])) for b in bases for s in sites]
    result = subprocess.run(
        [exe], input="\n".join(lines), text=True, capture_output=True, check=True
    )
    legs = [list(map(int, v.split())) for v in result.stdout.splitlines()]
    if len(legs) != len(lines):
        raise ValueError("Incomplete Rust distances")
    for i, base in enumerate(bases):
        base["legs"] = legs[i * len(sites) : (i + 1) * len(sites)]
        base["home"] = min(range(len(sites)), key=lambda j: base["legs"][j][0])


def pack(folder, key, exe, source, *, public_places=None):
    # Only the local Blumenau profile can use the municipal campaign.
    if public_places is not None and source is not None:
        raise ValueError("Cannot mix public places and station records")
    towns = public_places if public_places is not None else TOWNS[key]
    file = folder / ("osm.json" if key == "br" else f"{key}.json")
    doc = json.loads(file.read_text())
    nodes = {e["id"]: e for e in doc["elements"] if e["type"] == "node"}
    bases = [dict(id=str(i), **place(nodes[n])) for i, n in enumerate(BASES[key])]
    sites = (
        stations(source)
        if key == "br" and public_places is None
        else [
            dict(id=str(i + 1), address=nodes[n]["tags"]["name"], **place(nodes[n]))
            for i, n in enumerate(towns)
        ]
    )
    chart(exe, bases, sites)
    raster, origin = terrain(folder, key)
    for item in bases + sites:
        item["xy"] = [
            round(a - b, 2) for a, b in zip(pixel(*item["ll"]), origin, strict=True)
        ]
    labels = [
        place(n)
        for n in nodes.values()
        if n["tags"].get("place") in ("town", "city", "suburb")
        and n["tags"].get("name")
        and n["id"] not in BASES[key] + towns
    ]
    layers = vectors(doc, origin)
    if key == "bkk":
        layers["ocean"] = ocean(layers["coast"], len(tiles(key)[1]) * 256)
    return dict(
        region=key,
        waterways=names(doc, origin),
        sites=sites,
        bases=bases,
        terrain=raster,
        origin=origin,
        labels=labels,
        vectors=layers,
        boundary=country(folder, key),
        date=doc["osm3s"]["timestamp_osm_base"][:10],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("tmp/regional-inputs"))
    parser.add_argument("--output", type=Path, default=Path("tmp/region-board"))
    parser.add_argument("--download", action="store_true")
    parser.add_argument(
        "--region", choices=BASES, help="Build only the selected terrain pack"
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(
            "../HydroShield-data/data/raw/blumenau/surface-water-campaign-2026-10.json"
        ),
    )
    args = parser.parse_args()
    if args.download:
        retrieve(args.inputs, args.region)
    args.output.mkdir(parents=True, exist_ok=True)
    globe = args.output / "globe.json"
    snapshot = globe_layers(args.inputs)
    globe.with_suffix(".part").write_text(
        json.dumps(snapshot, separators=(",", ":"), allow_nan=False)
    )
    globe.with_suffix(".part").replace(globe)
    with tempfile.TemporaryDirectory() as folder:
        exe = Path(folder) / "legs"
        subprocess.run(
            ["rustc", "--edition=2024", "-O", "scripts/region.rs", "-o", exe],
            check=True,
        )
        for key in [args.region] if args.region else BASES:
            result = pack(args.inputs, key, exe, args.source)
            data = json.dumps(result, separators=(",", ":"), allow_nan=False).encode()
            dest = args.output / f"{key}.json"
            staging = dest.with_suffix(".part")
            staging.write_bytes(data)
            staging.replace(dest)
            print(key, len(result["sites"]), len(data), sha256(data).hexdigest())


if __name__ == "__main__":
    main()
