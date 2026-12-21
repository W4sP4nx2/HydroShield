"""Single-instance Railway rehearsal for the public demo. No cluster or MCP routes."""

from collections import Counter
import os
from pathlib import Path
import re
from time import monotonic
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from hydroshield.sessions import ACCESS, SignInOff

ROOT = Path(__file__).resolve().parent
SESSION_ROUTES = {("POST", "/demo/session"), ("POST", "/demo/session/renew"), ("DELETE", "/demo/session")}


def origin_for(value: str) -> str:
    """Accept one canonical HTTPS origin or an explicit local test port."""
    if not re.fullmatch(
        r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
        r"|http://(?:127\.0\.0\.1|localhost):[1-9][0-9]{0,4}", value
    ):
        raise ValueError("Configure one public HTTPS origin or a loopback test origin")
    urlsplit(value).port  # Reject ports outside the TCP range.
    return value


class MinuteLimits:
    """One process, bounded counters. Ignore client-supplied forwarding headers."""

    def __init__(self):
        self.until = 0
        self.counts = Counter()

    def allow(self, peer, write, now):
        if now >= self.until:
            self.until = now + 60
            self.counts.clear()
        key = (peer, write)
        if key not in self.counts and len(self.counts) >= 4096:
            return False
        self.counts[key] += 1
        return self.counts[key] <= (30 if write else 600)


def protect(app, origin, sessions):
    limits = MinuteLimits()
    expected = urlsplit(origin)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        headers = request.headers
        if headers.getlist("host") != [expected.netloc]:
            return Response(status_code=403)
        path, method = request.scope["path"], request.method
        write = method not in {"GET", "HEAD"}
        peer = request.client.host if request.client else "unknown"
        if not limits.allow(peer, write, monotonic()):
            return Response(status_code=429, headers={"Retry-After": "60"})
        if (write or "origin" in headers) and headers.getlist("origin") != [origin]:
            return Response(status_code=403)
        if path.startswith(("/demo/cluster", "/demo/plugins", "/demo/replay/performance", "/edge/")):
            return Response(status_code=404)
        if any(name in headers for name in ("x-ai-key", "x-openrouter-key", "x-api-key", "authorization")):
            return Response(status_code=403)
        if write:
            # Only the sign-in lifecycle can start without an active access token.
            if (method, path) not in SESSION_ROUTES:
                claims = sessions.signer.read(request.cookies.get(ACCESS))
                try:
                    if not claims or not sessions.active(claims):
                        return Response(status_code=401)
                except SignInOff:
                    return Response(status_code=503)
            if "transfer-encoding" in headers:
                return Response(status_code=413)
            size = headers.get("content-length", "0" if method == "DELETE" else "")
            if not size.isdecimal() or len(size) > 5 or int(size) > 16384:
                return Response(status_code=413)
        # TLS is terminated at the single configured origin, never inferred from a header.
        request.scope["scheme"] = expected.scheme
        result = await call_next(request)
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Referrer-Policy"] = "no-referrer"
        result.headers["X-Frame-Options"] = "DENY"
        result.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if path.startswith("/assets/") and result.status_code == 200
            else "no-store"
        )
        return result


def create_app():
    origin = origin_for(os.environ.get("HYDROSHIELD_PUBLIC_ORIGIN", ""))
    host = urlsplit(origin).hostname
    if len(os.environ.get("HYDROSHIELD_JWT_SECRET", "").strip()) < 32:
        raise RuntimeError("Supply a dedicated demo session signing secret")
    if any(os.getenv(name) for name in (
        "DATABASE_URL", "HYDROSHIELD_CLUSTER", "HYDROSHIELD_STAGING_ORIGIN",
        "HYDROSHIELD_AGENTS_URL", "HYDROSHIELD_MCP_KEY",
        "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY",
    )) or any(name.endswith("REDIS_URL") and value for name, value in os.environ.items()):
        raise RuntimeError("Private services cannot be attached to this public rehearsal")
    os.environ.update(
        HYDROSHIELD_AGENT_KEY_MODE="header", HYDROSHIELD_ALLOW_SERVER_KEY="0",
        HYDROSHIELD_AGENTS_READY_URL=origin + "/agents/ready",
        HYDROSHIELD_AGENT_ALLOWED_HOSTS=host, HYDROSHIELD_ENV_FILE="",
        HYDROSHIELD_CORS_ORIGINS="", HYDROSHIELD_SATELLITE_MODEL_DIR=str(ROOT / "satellite-model"),
        HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT=str(ROOT / "outputs/HydroShield-public-study-v5.json"),
    )
    from backend.agents.app import create_app as agents
    from backend.intake_demo import create_app as dashboard
    from backend.health_routes import register as health_routes
    from uvicorn.middleware.wsgi import WSGIMiddleware

    demo = dashboard(ROOT / "state/demo.sqlite3", public_demo=True)
    demo.user_middleware = [m for m in demo.user_middleware if m.cls is not TrustedHostMiddleware]
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    protect(app, origin, demo.state.sessions)
    public = ROOT / "public"

    @app.get("/")
    @app.get("/index.html")
    @app.get("/HydroShield-product-demo.html")
    def index():
        return FileResponse(public / "index.html")

    @app.get("/intake-rehearsal")
    @app.get("/intake-rehearsal.html")
    def intake():
        return FileResponse(public / "intake-rehearsal.html")

    def dashboard_ready():
        if not (public / "index.html").is_file() or not (ROOT / "state/demo.sqlite3").is_file():
            raise FileNotFoundError
        return "Dashboard, public map and temporary demo records available."

    # Probe the mounted agent directly. Never loop through a public proxy or DNS.
    health_routes(app, dashboard_ready, transport=httpx.ASGITransport(app=app))
    app.mount("/assets", StaticFiles(directory=public / "assets"))
    app.mount("/agents", WSGIMiddleware(agents()))
    app.mount("/", demo)
    return app


if __name__ == "__main__":
    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
                proxy_headers=False, access_log=False)
