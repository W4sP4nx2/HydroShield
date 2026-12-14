"""Verify the city's surface-water snapshot against the public satellite scope."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re


SOURCE_URI = "https://servicos.blumenau.sc.gov.br/monitoramento-hidrico/api/pontos/latest"
SOURCE_CRS = "EPSG:31982"
OUTPUT_CRS = "EPSG:4326"
SITE_ID = re.compile(r"Ponto ([1-9][0-9]*)")
MEASUREMENTS = {
    "OD_mg_l": {"name": "dissolved oxygen", "unit": "mg/L"},
    "DBO5_mg_l": {"name": "five-day biochemical oxygen demand", "unit": "mg/L"},
    "pH": {"name": "pH", "unit": "pH"},
    "IQA___LABB": {"name": "Índice de Qualidade da Água", "unit": "index"},
}


def _utc(value: str) -> datetime:
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() != timedelta(0):
        raise ValueError("expected an explicit UTC timestamp")
    return instant.astimezone(UTC)


def _number(value: object) -> bool:
    return type(value) in (int, float) and isfinite(value)


def _city_sites(campaign: dict, published_time: datetime) -> list[dict]:
    geojson = campaign["geojson"]
    if geojson.get("type") != "FeatureCollection" or not geojson.get("features"):
        raise ValueError("expected a nonempty Blumenau feature collection")
    sites = []
    ids = set()
    for feature in geojson["features"]:
        if feature.get("type") != "Feature":
            raise ValueError("expected a city station feature")
        properties = feature["properties"]
        match = SITE_ID.fullmatch(properties["Pontos"])
        if match is None or match[0] in ids:
            raise ValueError("invalid or duplicate Blumenau station ID")
        ids.add(match[0])
        if type(properties["data"]) is not int or (
            datetime.fromtimestamp(properties["data"] / 1000, UTC) != published_time
        ):
            raise ValueError(f"{match[0]} timestamp differs from the campaign label")
        geometry = feature["geometry"]
        point = geometry["coordinates"]
        if geometry.get("type") != "Point" or len(point) != 2 or not all(map(_number, point)):
            raise ValueError(f"invalid projected point for {match[0]}")
        readings = {key: properties[key] for key in MEASUREMENTS}
        if any(value is not None and not _number(value) for value in readings.values()):
            raise ValueError(f"invalid numeric reading for {match[0]}")
        sites.append({
            "site_id": match[0], "site_number": int(match[1]), "location": properties["Local"],
            "coordinates_source_crs": point, "measurements": readings,
        })
    return sorted(sites, key=lambda site: site["site_number"])


def audit(source: Path, satellite_context: Path) -> dict:
    from rasterio.warp import transform

    raw, reference = source.read_bytes(), satellite_context.read_bytes()
    campaign, context = json.loads(raw), json.loads(reference)
    published_time = _utc(campaign["data_coleta"])
    sites = _city_sites(campaign, published_time)
    xs, ys = zip(*(site["coordinates_source_crs"] for site in sites), strict=True)
    longs, lats = transform(SOURCE_CRS, OUTPUT_CRS, xs, ys)
    west, south, east, north = context["bounds_wgs84"]
    start, end = map(_utc, context["observation_window_utc"])
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90 and start <= end):
        raise ValueError("invalid satellite area or observation window")
    time_overlaps = start <= published_time <= end
    for site, longitude, latitude in zip(sites, longs, lats, strict=True):
        if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
            raise ValueError(f"could not project {site['site_id']} onto WGS84")
        site["coordinates_wgs84"] = [longitude, latitude]
        site["inside_satellite_aoi"] = west <= longitude <= east and south <= latitude <= north
    inside = sum(site["inside_satellite_aoi"] for site in sites)
    summary = {}
    for key in MEASUREMENTS:
        values = [site["measurements"][key] for site in sites if site["measurements"][key] is not None]
        summary[key] = {
            "present": len(values), "min": min(values, default=None), "max": max(values, default=None)
        }
    return {
        "source": {
            "uri": SOURCE_URI,
            "publisher": "Prefeitura de Blumenau, Secretaria do Meio Ambiente e Sustentabilidade",
            "sha256": sha256(raw).hexdigest(),
            "campaign_reference": campaign["data_referencia"],
            "published_collection_time_utc": published_time.isoformat(),
            "time_grain": "campaign",
            "coordinates_source_crs": SOURCE_CRS,
            "coordinates_output_crs": OUTPUT_CRS,
            "omitted_source_fields_without_verified_units": [
                "Coli_Fec_N", "N_total_mg", "P_total_mg", "Sol_Totais", "Turbidez_u"
            ],
        },
        "site_count": len(sites),
        "measurements": MEASUREMENTS,
        "summary": summary,
        "sites": sites,
        "comparison": {
            "satellite_context_sha256": sha256(reference).hexdigest(),
            "satellite_context_case_id": context["case_id"],
            "sites_inside_satellite_aoi": inside,
            "campaign_within_satellite_window": time_overlaps,
            "sites_inside_aoi_and_window": inside if time_overlaps else 0,
        },
        "status_30_minute": "unavailable_campaign_only",
        "status_2_hour": "unavailable_campaign_only",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--satellite-context", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.source, args.satellite_context)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
