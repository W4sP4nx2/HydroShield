"""Vercel function: the HydroShield dashboard and operator walkthrough (synthetic data only).

Intake decisions are shared through Redis for six hours when the site has one. Other state lives in /tmp and resets when an
instance is recycled. There is no key here.
vercel.json routes /agents/* to the agents function and the listed /edge paths, none of which write, to the model service on Railway.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
for name in ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
    os.environ.pop(name, None)
os.environ.pop("HYDROSHIELD_AGENTS_URL", None)
# A preview must check its own agents. Never derive this destination from the request.
deployment = "hydroshield-demo.vercel.app"
if os.getenv("VERCEL_ENV") == "preview":
    deployment = os.getenv("VERCEL_URL", "")
if not re.fullmatch(r"hydroshield-demo(?:-[a-z0-9-]+)?\.vercel\.app", deployment):
    raise RuntimeError("Unexpected HydroShield deployment host")
os.environ["HYDROSHIELD_AGENTS_READY_URL"] = f"https://{deployment}/agents/ready"

from starlette.middleware.trustedhost import TrustedHostMiddleware  # noqa: E402

from backend.intake_demo import create_app  # noqa: E402

STATE = Path(os.environ.get("HYDROSHIELD_STATE", Path(tempfile.gettempdir()) / "hydroshield-demo.sqlite3"))
HOSTS = [name.strip() for name in os.environ.get(
    "HYDROSHIELD_ALLOWED_HOSTS", "*.vercel.app,localhost,127.0.0.1").split(",") if name.strip()]


ROUTE = re.compile(rb"(?:^|&)path=[^&]*")  # Vercel adds the matched route to the query. Nothing here uses that name.


class ForwardedProto:
    """Use the scheme the visitor's browser used (Vercel terminates HTTPS), and the query they sent."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope = dict(scope, query_string=ROUTE.sub(b"", scope.get("query_string", b"")).strip(b"&"))
            for name, value in scope.get("headers", []):
                if name == b"x-forwarded-proto":
                    proto = value.decode("latin-1").split(",")[0].strip()
                    if proto in ("http", "https"):
                        scope = dict(scope, scheme=proto)
                    break
        await self.app(scope, receive, send)


from hydroshield.events import install  # noqa: E402

install()
app = create_app(STATE, public_demo=True)
app.user_middleware = [item for item in app.user_middleware if item.cls is not TrustedHostMiddleware]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)
app.add_middleware(ForwardedProto)


@app.get("/api/health", include_in_schema=False)
def health() -> dict:
    return {"status": "ok", "mode": "synthetic demo", "flood_model_api": "Railway, without its write routes", "server_key": False}
