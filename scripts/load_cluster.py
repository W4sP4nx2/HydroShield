"""Loopback-only comparison on verified synthetic cases. No provider calls or remote targets."""
import argparse
import asyncio
from collections import Counter
import json
from math import ceil
from time import monotonic

import httpx

URL = "http://127.0.0.1:8870"


def percentile(data, q):
    return round(sorted(data)[max(0, ceil(len(data) * q) - 1)], 1) if data else None


async def exercise(count, seconds):
    stats, pending, observations = [], [], []
    start = asyncio.Event()

    async def visit(index):
        async with httpx.AsyncClient(base_url=URL, trust_env=False, headers={"Origin": URL}, timeout=10) as client:
            signed = await client.post("/demo/session", json={"account": "demo-operator"})
            signed.raise_for_status()
            initial = (await client.get("/demo/intake/state")).raise_for_status().json()
            case = next(row for row in initial["cases"] if row["case_id"] == "INTAKE-01")
            ack = {"confirmed": True, "reviewer": "Trial", "evidence_sha256": case["evidence_sha256"]}
            await start.wait()
            step = index % 20
            until = monotonic() + seconds
            await asyncio.sleep(index / count * .75)
            while monotonic() < until:
                before = monotonic()
                category = "read" if step < 16 else "job" if step < 19 else "action"
                try:
                    if category == "read":
                        r = await client.get("/demo/roles" if step % 2 else "/demo/intake/state")
                    elif category == "job":
                        r = await client.post("/demo/cluster/jobs", json={"kind": "rust"})
                        if r.status_code == 202:
                            pending.append((r.json()["url"], dict(client.cookies)))
                    else:
                        r = await client.post("/demo/intake/cases/INTAKE-01/acknowledge", json=ack)
                    status, replica = r.status_code, r.headers.get("x-hs-replica", "-")
                except httpx.TransportError:
                    status, replica = 0, "-"
                stats.append((category, status, (monotonic() - before) * 1000, replica))
                step = (step + 1) % 20
                await asyncio.sleep(max(0, 1 - monotonic() + before))

    async with httpx.AsyncClient(base_url=URL, trust_env=False, timeout=10) as monitor:
        first = (await monitor.get("/demo/cluster")).raise_for_status().json()
        tasks = [asyncio.create_task(visit(i)) for i in range(count)]
        await asyncio.sleep(1.5)
        start.set()
        while not all(t.done() for t in tasks):
            await asyncio.sleep(2)
            sample = await monitor.get("/demo/cluster")
            if sample.is_success:
                observations.append(sample.json()["queue"])
        await asyncio.gather(*tasks)
        missing = 0
        for path, cookies in pending:
            # A lookup is scoped to its original browser.
            monitor.cookies.clear()
            monitor.cookies.update(cookies)
            for _ in range(25):
                r = await monitor.get(path)
                if not r.is_success or r.json()["state"] not in ("queued", "running"):
                    break
                await asyncio.sleep(.25)
            missing += int(not r.is_success or r.json()["state"] != "succeeded")
    times = {kind: [ms for k, status, ms, _ in stats if k == kind and 200 <= status < 300]
             for kind in ("read", "job", "action")}
    errors = sum(not (200 <= status < 300) and status != 429 for _, status, _, _ in stats)
    return {"clients": count, "seconds": seconds, "initial_replicas": first["ready"],
            "requests": len(stats), "rps": round(len(stats) / seconds, 1),
            "status": dict(Counter(status for _, status, _, _ in stats)),
            "replicas": dict(Counter(server for *_, server in stats)), "unexpected": errors,
            "accepted": len(pending), "missing_or_failed": missing,
            "oldest_seconds": max((p["oldest"] for p in observations), default=0),
            "latency_ms": {kind: [percentile(data, q) for q in (.5, .95, .99)] for kind, data in times.items()}}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seconds", type=int, choices=range(10, 301), metavar="10..300", default=300)
    p.add_argument("--clients", nargs="+", type=int, choices=[1, 10, 50], default=[1, 10, 50])
    args = p.parse_args()
    for clients in args.clients:
        print(json.dumps(asyncio.run(exercise(clients, args.seconds))), flush=True)
