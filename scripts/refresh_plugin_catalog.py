"""Print a reviewable metadata snapshot. Never fetch or execute a server package."""

from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime
from urllib.parse import quote

import httpx

# Reviewed public destinations. A changed endpoint or repository requires another review.
SOURCES = {
    "earthdata": (
        "io.github.nasa/earthdata-mcp",
        "nasa/earthdata-mcp",
        "https://cmr.earthdata.nasa.gov/mcp/v1",
    ),
}
# HydroShield's own server (backend/agents_mcp.py). It has no registry listing, so its entries are fixed here.
OWN = {
    "discharge": {"id": "hydroshield/agents-mcp#get_river_discharge", "repo": None, "endpoint": "http://127.0.0.1:8791/mcp?plugin=discharge",
                  "version": "0.1.0", "published": "2026-12-20", "stars": 0, "own": True},
    "samples": {"id": "hydroshield/agents-mcp#count_turbidity_results", "repo": None, "endpoint": "http://127.0.0.1:8791/mcp?plugin=samples",
                "version": "0.1.0", "published": "2026-12-20", "stars": 0, "own": True},
}
REGISTRY = "https://registry.modelcontextprotocol.io/v0.1/servers/"
OFFICIAL = "io.modelcontextprotocol.registry/official"


def listing(client: httpx.Client, name: str, repo: str, endpoint: str) -> dict:
    url = REGISTRY + quote(name, safe="") + "/versions/latest"
    entry = client.get(url).raise_for_status().json()
    server = entry["server"]
    meta = entry["_meta"][OFFICIAL]
    if (
        server["name"] != name
        or meta["status"] != "active"
        or meta["isLatest"] is not True
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", server["version"])
        or server["remotes"] != [{"type": "streamable-http", "url": endpoint}]
        or server.get("repository", {}).get("url") not in (None, f"https://github.com/{repo}")
    ):
        raise ValueError(f"Review the changed registry listing for {name}")
    repository = client.get("https://api.github.com/repos/" + repo).raise_for_status().json()
    stars = repository["stargazers_count"]
    if repository["full_name"].lower() != repo or repository["archived"] or type(stars) is not int or stars < 0:
        raise ValueError(f"Review the source repository for {name}")
    published = datetime.fromisoformat(meta["publishedAt"])
    if not published.tzinfo:
        raise ValueError("Missing publication time zone")
    return {
        "id": name,
        "repo": repo,
        "endpoint": endpoint,
        "version": server["version"],
        "published": published.astimezone(UTC).date().isoformat(),
        "stars": stars,
    }


def snapshot(client: httpx.Client) -> str:
    entries = {**{key: listing(client, *source) for key, source in SOURCES.items()}, **OWN}
    data = {"checked": datetime.now(UTC).date().isoformat(), "entries": entries}
    return "// Reviewed sources in scripts/refresh_plugin_catalog.py\nwindow.HydroShieldRegistry = " + json.dumps(
        data, indent=2
    ) + ";"


if __name__ == "__main__":
    try:
        with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as session:
            print(snapshot(session))
    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError) as error:
        sys.exit(f"Catalog refresh failed. Keep the existing snapshot. {error}")
