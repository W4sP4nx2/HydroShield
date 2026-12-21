"""Read-only atlas, exclusive to the loopback gateway. No user-defined proxy targets."""

import json
import math
import os
from pathlib import Path
import re
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

ROOT = Path(__file__).resolve().parents[2] / "tmp" / "region-board"
PUBLIC_KEY = "HYDROSHIELD_MAPS_EMBED_BROWSER_KEY"
HEADERS = {
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


def embed_key():
    value = os.environ.get(PUBLIC_KEY, "")
    if not os.getenv("HYDROSHIELD_STAGING_ORIGIN") and re.fullmatch(
        r"[A-Za-z0-9_-]{30,80}", value
    ):
        return value
    return None


def path_for(request, region):
    if request.headers.get("host") not in {
        "127.0.0.1:8870",
        "localhost:8870",
    } or os.getenv("HYDROSHIELD_STAGING_ORIGIN"):
        raise HTTPException(403)
    if region not in {"br", "th", "bkk", "globe"} or request.url.query:
        raise HTTPException(404)
    path = ROOT / f"{region}.json"
    if path.is_symlink() or not path.is_file():
        raise HTTPException(503, "Local map unavailable")
    return path


def register(app):
    @app.get("/demo/cluster/region/{region}")
    def atlas(request: Request, region: str):
        return FileResponse(
            path_for(request, region), media_type="application/json", headers=HEADERS
        )

    @app.get("/demo/cluster/region/{region}/embed/{site}")
    def maps(request: Request, region: str, site: str):
        path = path_for(request, region)
        key = embed_key()
        if not key or region == "globe":
            raise HTTPException(404)
        item = next(
            (
                row
                for row in json.loads(path.read_bytes())["sites"]
                if row["id"] == site
            ),
            None,
        )
        if not item:
            raise HTTPException(404)
        lon, lat = item["ll"]
        if not (
            math.isfinite(lon)
            and abs(lon) <= 180
            and math.isfinite(lat)
            and abs(lat) <= 90
        ):
            raise HTTPException(503)
        params = urlencode(
            {
                "key": key,
                "q": f"{lat:.6f},{lon:.6f}",
                "zoom": 15,
                "maptype": "satellite",
            }
        )
        return RedirectResponse(
            "https://www.google.com/maps/embed/v1/place?" + params, headers=HEADERS
        )
