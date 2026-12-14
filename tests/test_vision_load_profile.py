import asyncio
import json

import httpx

from run_signed_vision_rehearsal import load_phase


async def response_for(request):
    body = json.loads(request.content)
    if body["basin_id"] == "not-approved":
        return httpx.Response(
            403,
            headers={"cache-control": "no-store"},
            json={"detail": "Vision scope is not approved by the active release"},
        )
    degraded = body["frame_path"] == "degraded.png"
    return httpx.Response(200, headers={"cache-control": "no-store"}, json={
        "status": "SENSOR_DEGRADED" if degraded else "NEEDS_HUMAN_REVIEW",
        "capture": {
            "station_id": "station-1", "camera_id": "camera-1",
            "record_id": "capture-2" if degraded else "capture-1",
        },
        "vision": None if degraded else {
            "water_fraction": 0.47, "water_probability": 0.9, "shoreline_points": [[2, 4]],
        },
        "alert_card": None,
    })


def test_paced_load_keeps_the_configured_mix_and_denominators():
    async def profile():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(response_for), base_url="http://test",
        ) as client:
            return await load_phase(client, 2, duration=1, arrival_rate=10)

    result = asyncio.run(profile())
    assert result["arrival_rate_per_second"] == 10
    assert result["offered_requests"] == result["requests"] == 10
    assert result["offered_eligible_frames"] == result["successful_inferences"] == 6
    assert result["client_drops_by_input"] == result["unexpected"] == {}
    assert result["duration_seconds"] >= 1


def test_paced_load_counts_arrivals_lost_to_client_capacity():
    async def profile():
        release = asyncio.Event()

        async def blocked_until_after_window(request):
            await release.wait()
            return await response_for(request)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(blocked_until_after_window), base_url="http://test",
        ) as client:
            pending = asyncio.create_task(load_phase(client, 1, duration=1, arrival_rate=10))
            await asyncio.sleep(1.1)
            release.set()
            return await pending

    result = asyncio.run(profile())
    assert result["offered_requests"] == 10
    assert result["requests"] == 1
    assert sum(result["client_drops_by_input"].values()) == 9
    assert result["successful_inferences"] == 1
    assert result["busy_responses"] == 0
