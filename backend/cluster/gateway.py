"""Local reverse proxy to two fixed, loopback dashboard/agent pairs."""
import asyncio
from contextlib import asynccontextmanager
from itertools import count
import os
import random
import secrets
import time
from uuid import uuid4

from fastapi import FastAPI, Request, Response
import httpx
from starlette.middleware.trustedhost import TrustedHostMiddleware

from hydroshield import cluster
from .db import transaction
from . import region

PORTS = (8871, 8872)
COOKIE_PREFIX = "hs_trial_"
HOP = {"connection", "transfer-encoding", "keep-alive", "proxy-authenticate", "proxy-authorization",
       "upgrade", "te", "trailer", "content-length", "content-encoding", "set-cookie", "x-hs-route"}


def record(rows):
    with transaction() as db:
        with db.cursor() as cursor:
            cursor.executemany("""INSERT INTO hs_requests(trace,service,route,status,ms,retries)
                                  VALUES(%s,%s,%s,%s,%s,%s)""", rows)


async def monitor(client, live, queue):
    async def ready(port):
        try:
            # Use the same read budget as a forwarded GET while both stores are checked.
            result = await client.get(f"http://127.0.0.1:{port}/ready", timeout=httpx.Timeout(8, connect=1))
            live[port] = result.status_code == 200
        except httpx.HTTPError:
            live[port] = False

    while True:
        await asyncio.gather(*(ready(p) for p in PORTS))
        try:
            await asyncio.to_thread(cluster.cache().set, cluster.prefix() + "ready",
                                    ",".join(str(p) for p in PORTS if live[p]), ex=10)
            if queue:
                batch = queue[:1000]
                await asyncio.to_thread(record, batch)
                del queue[:len(batch)]
        except Exception as err:
            print("Gateway metrics unavailable", type(err).__name__, flush=True)
        await asyncio.sleep(1)


def gateway():
    live, queue, turns = {}, [], count()
    async def clear_cookies(response):
        # Gateway requests carry an explicit per-browser cookie header.
        client.cookies.clear()

    client = httpx.AsyncClient(trust_env=False, timeout=90, follow_redirects=False,
                               event_hooks={"response": [clear_cookies]})

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(monitor(client, live, queue))
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await client.aclose()

    app = FastAPI(lifespan=lifespan, docs_url=None, openapi_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    region.register(app)

    @app.api_route("/{path:path}", methods=["GET", "POST", "HEAD", "PUT", "DELETE", "PATCH", "OPTIONS"])
    async def forward(request: Request, path: str):
        start, trace = time.monotonic(), uuid4().hex
        if request.headers.get("host") not in {"localhost:8870", "127.0.0.1:8870"}:
            return Response(status_code=403)
        ports = [p for p in PORTS if live.get(p)]
        if not ports:
            return Response(status_code=503, headers={"Retry-After": "2"})
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 1024 * 1024:
                return Response(status_code=413)
        headers = {k: v for k, v in request.headers.items() if k in {
            "host", "origin", "content-type", "accept", "authorization", "x-api-key", "x-ai-key",
            "x-openrouter-key", "a2a-version", "if-none-match", "idempotency-key"}}
        cookies = {k[len(COOKIE_PREFIX):]: v for k, v in request.cookies.items() if k.startswith(COOKIE_PREFIX)}
        new_visitor = "hydroshield_agents" not in cookies
        if new_visitor:
            cookies["hydroshield_agents"] = secrets.token_urlsafe(32)
        headers.update({"x-hs-proxy": os.environ["HYDROSHIELD_PROXY_KEY"], "x-request-id": trace,
                        "cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
                        "accept-encoding": "identity"})
        first = next(turns) % len(ports)
        tries = 3 if request.method in ("GET", "HEAD") else 1
        for retry in range(tries):
            port = ports[(first + retry) % len(ports)]
            url = httpx.URL(f"http://127.0.0.1:{port}").copy_with(
                raw_path=request.scope["raw_path"] + (b"?" + request.scope["query_string"] if request.scope["query_string"] else b""))
            # Explicit Request avoids client cookie merging across visitors. The origin is fixed.
            try:
                outgoing = httpx.Request(request.method, url, headers=headers, content=bytes(body))
                if tries > 1:
                    outgoing.extensions["timeout"] = httpx.Timeout(8, connect=1).as_dict()
                result = await client.send(outgoing)
                if result.status_code not in (502, 503, 504) or "retry-after" in result.headers:
                    break
            except httpx.TransportError:
                live[port] = False
                result = httpx.Response(503)
            if retry + 1 < tries:
                await asyncio.sleep(random.uniform(.02, .06) * (2 ** retry))
        replica = "A" if port == PORTS[0] else "B"
        route = result.headers.get("x-hs-route", "unavailable")
        if len(queue) < 20000:
            queue.append((trace, replica, route, result.status_code, int((time.monotonic() - start) * 1000), retry))
        content = result.content
        if path in ("", "HydroShield-product-demo.html", "intake-rehearsal") and result.status_code == 200:
            host = request.url.hostname.encode()
            content = content.replace(b"connect-src 'self';", b"connect-src 'self' http://" + host + b":8873;", 1)
            if region.embed_key():
                content = content.replace(b"frame-src 'self';", b"frame-src 'self' https://www.google.com;", 1)
                content = content.replace(b"<head>", b'<head><meta name="hs-maps" content="embed">', 1)
            content = content.replace(b"<head>", b'<head><meta name="hs-cluster" content="local">', 1)
        out = Response(content=content, status_code=result.status_code,
                       headers={k: v for k, v in result.headers.items() if k not in HOP})
        out.headers.update({"X-Request-ID": trace, "X-HS-Replica": replica, "Cache-Control": "no-store"})
        for value in result.headers.get_list("set-cookie"):
            out.headers.append("set-cookie", COOKIE_PREFIX + value)
        if new_visitor:
            out.set_cookie(COOKIE_PREFIX + "hydroshield_agents", cookies["hydroshield_agents"],
                           httponly=True, samesite="strict")
        return out

    return app
