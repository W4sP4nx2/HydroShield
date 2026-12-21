"""Run with HYDROSHIELD_CLUSTER_TEST=1 on isolated database ports."""
import asyncio
from dataclasses import replace

import pytest

from backend.cluster import river, river_engine, river_feed
from hydroshield import cluster
from tests.test_cluster import dashboard, isolated, isolated_stores as isolated_stores
from tests.test_river_monitor import NOW, native, packet, station


@isolated
@native
def test_replicas_share_rust_monitor_and_isolate_modes(tmp_path):
    async def exercise():
        seen = []
        reference = river_feed.parse(packet(station()), NOW)
        reference = replace(reference, rain=tuple((i*3600, 100) for i in range(-7, 1)))
        now = reference.checked

        async def fetch():
            seen.append(1)
            return reference if len(seen) == 1 else None

        async def climate():
            return [{"season": "SON", "year": 2026, "value": -0.9}]

        root = "/demo/cluster/river/"
        with dashboard(tmp_path / "a") as a, dashboard(tmp_path / "b") as b:
            async with river_engine.Engine() as engine:
                service = river.Publisher(cluster.cache(), engine, fetch, climate)
                assert a.get(root + "unknown").status_code == 422
                assert a.get(root + "public?url=bogus").status_code == 400
                assert b.post(root + "public").status_code == 405
                assert a.get(root + "public").json()["status"] == "offline"
                await service.update(now)
                assert b.get(root + "public").json()["status"] == "loading"
                await asyncio.sleep(0)
                await service.update(now + 1)
                result = a.get(root + "public")
                assert result.headers["cache-control"] == "no-store"
                public = result.json()
                assert public == b.get(root + "public").json()
                assert public["seasons"] == await climate()
                assert public["method"] == "rain" and public["rain_6h"] == 600
                assert public["forecast"] == [1079, 1087, 1093] and public["crossing"] is None
                assert public["benchmark"]["year"] == 2025 and public["benchmark"]["all"]["n"] > 0
                assert public["history"][-1] == [0, 1070] and public["quality"] == 130
                assert a.get(root + "demo").json()["status"] == "loading"
                b.get(root + "gap")
                await service.update(now + 6)
                wave = a.get(root + "demo").json()
                assert wave["status"] == "ready" and wave["step"] == 300
                gap = a.get(root + "gap").json()
                assert gap["status"] == "gap" and gap["forecast"] is None
                await service.update(now + 9)
                assert b.get(root + "demo").json()["tick"] == wave["tick"] + 1
                assert b.get(root + "public").json()["history"] == public["history"]
                assert seen == [1]
                await service.update(now + 310)
                await asyncio.sleep(0)
                await service.update(now + 311)
                outage = b.get(root + "public").json()
                assert outage["status"] == "unavailable" and "forecast" not in outage
                assert outage["seasons"] == await climate()
                assert len(seen) == 2

    asyncio.run(exercise())
