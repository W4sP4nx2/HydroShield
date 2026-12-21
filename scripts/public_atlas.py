"""Publish read-only geography for the hosted demo, without any cluster input."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from scripts.atlas_water import SOURCES, globe_layers
from scripts.regional_inputs import BOUNDS, tiles
from scripts.regional_pack import BASES, TOWNS, pack

# Public OpenStreetMap place nodes. Keep site numbers stable for shared links.
PLACES = {
    **TOWNS,
    "br": [
        262550518, 262551964, 262556272, 535020115, 416646704, 2836989393,
        2836989864, 2836990957, 2836990958, 2845819289, 2854221609, 2863371682,
        3394706875, 3394724627, 3394726522, 3397454971, 3397603360, 3397689063,
        3398242773, 3400804917, 3400811812,
    ],
}
# The reviewed OSM, Natural Earth and Mapzen snapshot. Recheck provenance on refresh.
INPUT_DIGEST = "066369134f45ead93fcff51183c45b06cad52ce8bd9894e6b4036b45ceaf1174"


def inputs() -> list[str]:
    names = {"osm.json", "th.json", "bkk.json", "countries.json"}
    names.update(f"{source}.json" for source in SOURCES.values())
    for key in BOUNDS:
        xs, ys = tiles(key)
        names.update(f"{x}-{y}.png" for x in xs for y in ys)
    return sorted(names)


def verify(folder: Path, snapshot: Path) -> None:
    digest = sha256()
    for name in inputs():
        file = folder / name
        if not file.is_file() or file.is_symlink():
            raise ValueError(f"Missing public basemap input {name}")
        content = file.read_bytes()
        digest.update(name.encode())
        digest.update(sha256(content).digest())
        (snapshot / name).write_bytes(content)
    if digest.hexdigest() != INPUT_DIGEST:
        raise ValueError("Public basemap inputs changed. Review before publication.")


def encode(data) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def publish(folder: Path, files) -> str:
    manifest = {"regions": {}}
    with TemporaryDirectory() as directory:
        snapshot = Path(directory)
        verify(folder, snapshot)
        exe = snapshot / "legs"
        subprocess.run(
            ["rustc", "--edition=2024", "-O", "scripts/region.rs", "-o", exe],
            check=True,
        )
        for key in BASES:
            data = pack(snapshot, key, exe, None, public_places=PLACES[key])
            if any(set(site) != {"id", "name", "address", "ll", "xy"} for site in data["sites"]):
                raise ValueError("Unexpected public location fields")
            places = {field: data[field] for field in ("region", "bases", "sites", "boundary")}
            terrain = {field: data[field] for field in (
                "region", "terrain", "origin", "labels", "vectors", "waterways", "date"
            )}
            places["asset"] = files.add("terrain-" + key, "json", encode(terrain))
            manifest["regions"][key] = places
        manifest["world"] = globe_layers(snapshot)
    return files.add("public-atlas", "json", encode(manifest))
