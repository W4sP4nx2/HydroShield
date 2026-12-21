"""Optional one-time public basemap download for the local dashboard, without keys."""

from math import asinh, tan, radians, pi
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
import json

QUERIES = {
    "osm": '[out:json][timeout:50][bbox:-27.071,-49.234,-26.615,-48.938];(way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified)$"];way["waterway"~"^(river|canal|stream)$"];way["natural"="water"]["water"~"^(river|lake|reservoir)$"];way["natural"="wood"];way["landuse"="forest"];way["leisure"="park"];node["place"~"^(suburb|city|town|village|neighbourhood)$"];);out geom;',
    "bkk": '[out:json][timeout:50][bbox:13.47,100.29,13.94,100.81];(way["highway"~"^(motorway|trunk|primary|secondary)$"];way["waterway"~"^(river|canal)$"];way["natural"="water"];way["natural"="coastline"];node["place"~"^(suburb|city|town|borough|district|quarter)$"];);out geom;',
    "th": '[out:json][timeout:50][bbox:18.62,98.76,18.985,99.2];(way["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"];way["waterway"~"^(river|canal)$"];way["natural"="water"]["water"~"^(river|lake|reservoir)$"];node["place"~"^(suburb|city|town|village)$"];);out geom;',
}

BOUNDS = {
    "bkk": (100.24, 13.98, 100.81, 13.34),
    "br": (-49.36, -26.61, -48.82, -27.09),
    "th": (98.68, 19.01, 99.28, 18.58),
}


def pixel(lon, lat):
    """World pixels at Web Mercator z12."""
    return [(lon + 180) / 360 * 1048576, (1 - asinh(tan(radians(lat))) / pi) * 524288]


def tiles(key):
    w, n, e, s = BOUNDS[key]
    x, y = [int(v // 256) for v in pixel(w, n)]
    u, v = [int(v // 256) for v in pixel(e, s)]
    return range(x, u + 1), range(y, v + 1)


def retrieve(folder: Path, region=None):
    folder.mkdir(parents=True, exist_ok=True)

    def save(url, filename):
        dest = folder / filename
        if dest.exists():
            return
        req = Request(
            url,
            headers={"User-Agent": "HydroShieldLocalResearch/1.0 (local map extract)"},
        )
        with urlopen(req, timeout=90) as resp:
            data = resp.read(40000000)
        if filename.endswith(".json"):
            doc = json.loads(data)
            if doc.get("remark") or not (doc.get("elements") or doc.get("features")):
                raise ValueError("Incomplete extract")
        elif not data.startswith(b"\x89PNG"):
            raise ValueError("Invalid elevation tile")
        dest.write_bytes(data)

    for name, query in QUERIES.items():
        if region and name != ("osm" if region == "br" else region):
            continue
        save(
            "https://overpass-api.de/api/interpreter?" + urlencode({"data": query}),
            name + ".json",
        )
    save(
        "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_admin_0_countries.geojson",
        "countries.json",
    )
    from scripts.atlas_water import SOURCES

    for source in SOURCES.values():
        save(
            f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/{source}.geojson",
            source + ".json",
        )
    for key in [region] if region else BOUNDS:
        xs, ys = tiles(key)
        for x in xs:
            for y in ys:
                save(
                    f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/12/{x}/{y}.png",
                    f"{x}-{y}.png",
                )
