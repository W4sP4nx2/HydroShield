"""Vercel function: the HydroShield review agents (Flask) under /agents.

Provider calls run here, outside the FastAPI dashboard. By default there is no server key: visitors send their
own with each request.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
if os.environ.get("HYDROSHIELD_CLUSTER") == "1":
    raise RuntimeError("The public demo cannot join a local cluster")
if os.environ.get("HYDROSHIELD_ALLOW_SERVER_KEY", "").lower() not in ("1", "true"):  # backend/agents/settings.py checks this again.
    for name in ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
        os.environ.pop(name, None)
os.environ.setdefault("HYDROSHIELD_AGENT_STATE", str(Path(tempfile.gettempdir()) / "hydroshield-agents"))
os.environ.setdefault("HYDROSHIELD_AGENT_ALLOWED_HOSTS", "*.vercel.app")
os.environ["HYDROSHIELD_AGENT_KEY_MODE"] = "header"
# Read-only status of the camera model service on Railway. No key or case data is sent.
os.environ.setdefault("HYDROSHIELD_VISION_STATUS_URL", "https://hydroshield-production.up.railway.app/v1/vision/readiness")
os.environ.setdefault("HYDROSHIELD_SATELLITE_MODEL_DIR", str(ROOT / "satellite-model"))
os.environ.setdefault("HYDROSHIELD_CORS_ORIGINS", "http://127.0.0.1:8765,http://localhost:8765")
os.environ.setdefault("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", str(ROOT / "outputs/HydroShield-public-study-v5.json"))

from werkzeug.middleware.proxy_fix import ProxyFix  # noqa: E402

from backend.agents.app import create_app  # noqa: E402


ROUTE = re.compile(r"(?:^|&)path=[^&]*")  # Vercel adds the matched route to the query. Nothing here uses that name.


class AgentPaths:
    """Map /agents/api/*, /agents/health and /agents/ready to the service's own paths. Agent cards already live under /agents."""

    def __init__(self, wsgi):
        self.wsgi = wsgi

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path.startswith("/agents/api/") or path in ("/agents/health", "/agents/ready"):
            environ = dict(environ, PATH_INFO=path.removeprefix("/agents"))
        return self.wsgi(dict(environ, QUERY_STRING=ROUTE.sub("", environ.get("QUERY_STRING", "")).strip("&")), start_response)


from hydroshield.events import install  # noqa: E402

install()
app = create_app()
app.wsgi_app = ProxyFix(AgentPaths(app.wsgi_app), x_for=1, x_proto=1, x_host=0, x_prefix=0)
