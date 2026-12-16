"""Flask gateway for the review agents: web page, A2A endpoints, human decision and metrics."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import httpx
from flask import Flask, Response, g, jsonify, request, send_from_directory

from hydroshield.byok import ByokFailure, OpenRouterByok
from hydroshield.public_indicator_receipt import read_public_indicators

from . import a2a, alerts, hydro_chat
from .crew import AGENTS, AgentInputError, Crew, evidence_agent
from .http_input import RequestError, read_body, read_text
from .openrouter import KEY_FORMAT, OpenRouter, OpenRouterError
from .satellite import ModelUnavailable, SatelliteModel

LOG = logging.getLogger("hydroshield.agents")
COOKIE = "hydroshield_agents"
KEY_HEADER = "X-OpenRouter-Key"
SESSION_SECONDS, MAX_SESSIONS, MAX_REVIEWS = 3600, 200, 30
# Other sites may read and run reviews here, but never record a decision.
CORS_PATHS = {f"/api/{name}" for name in (
    "state", "alerts", "metrics", "satellite", "key", "review", "live-test", "review-focus",
    "hydro/status", "hydro/search", "hydro/chat")}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
CSP = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class Sessions:
    """Keys and pending reviews live in memory only. A restart or one idle hour clears them."""

    def __init__(self) -> None:
        self._items: dict[str, dict] = {}
        self._lock = Lock()

    def get(self, session_id: str | None) -> tuple[str, dict]:
        now = monotonic()
        with self._lock:
            for old in [name for name, item in self._items.items() if now - item["seen"] > SESSION_SECONDS]:
                del self._items[old]
            if session_id not in self._items:
                if len(self._items) >= MAX_SESSIONS:
                    del self._items[min(self._items, key=lambda name: self._items[name]["seen"])]
                session_id = secrets.token_urlsafe(32)
                self._items[session_id] = {"key": None, "reviews": {}, "calls": deque(), "lock": Lock()}
            self._items[session_id]["seen"] = now
            return session_id, self._items[session_id]


class Metrics:
    def __init__(self) -> None:
        self._lock = Lock()
        self.counts: Counter[str] = Counter()
        self.latency: deque[int] = deque(maxlen=500)
        self.tokens, self.cost = 0, 0.0

    def observe(self, event: dict) -> None:
        with self._lock:
            self.counts[f"{event['agent']}.{event['outcome']}"] += 1
            if "latency_ms" in event:
                self.latency.append(event["latency_ms"])
            self.tokens += event.get("tokens") or 0
            self.cost += event.get("cost_usd") or 0
        LOG.info(json.dumps({"event": "agent_call", **event}))

    def count(self, name: str) -> None:
        with self._lock:
            self.counts[name] += 1

    def snapshot(self) -> dict:
        with self._lock:
            ordered = sorted(self.latency)
            rank = lambda q: ordered[min(len(ordered) - 1, int(q * len(ordered)))] if ordered else None  # noqa: E731
            return {"counts": dict(self.counts), "model_calls": len(ordered), "latency_p50_ms": rank(0.5),
                    "latency_p95_ms": rank(0.95), "tokens": self.tokens, "cost_usd": round(self.cost, 6)}


def _host_allowed(host: str | None, extra: tuple[str, ...]) -> bool:
    if host is None:
        return False
    return host in LOCAL_HOSTS or any(
        host.endswith(name[1:]) if name.startswith("*.") else host == name for name in extra)


def create_app(*, transport: httpx.BaseTransport | None = None, vision: httpx.Client | None = None,
               state_dir: Path | None = None, satellite: SatelliteModel | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 8192
    folder = Path(__file__).with_name("static")
    ledger = Path(state_dir or os.getenv("HYDROSHIELD_AGENT_STATE", "tmp/agents")) / "decisions.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger_lock = Lock()
    sessions, metrics = Sessions(), Metrics()
    router = OpenRouter(transport)
    byok = OpenRouterByok(transport)
    extra_hosts = tuple(
        name.strip().lower() for name in os.getenv("HYDROSHIELD_AGENT_ALLOWED_HOSTS", "").split(",") if name.strip())
    # "header": the browser sends its key with each request and this process keeps nothing.
    header_mode = os.getenv("HYDROSHIELD_AGENT_KEY_MODE", "session") == "header"
    scenes = satellite or SatelliteModel()
    # Exact addresses only. Empty, the default, keeps the service same-origin.
    cors_origins = {name.strip() for name in os.getenv("HYDROSHIELD_CORS_ORIGINS", "").split(",") if name.strip()}
    crew = Crew(router, vision=vision, satellite=scenes, observe=metrics.observe)

    def cross_origin() -> str | None:
        origin = request.headers.get("Origin")
        return origin if origin in cors_origins and request.path in CORS_PATHS else None

    @app.before_request
    def guard() -> Response | None:
        try:
            host = urlsplit(f"//{request.host}").hostname
        except ValueError:
            host = None
        if not _host_allowed(host, extra_hosts):
            raise RequestError(403, "This service does not answer on that address.")
        origin = request.headers.get("Origin")
        if request.method != "GET" and origin and origin != request.host_url.rstrip("/") and not cross_origin():
            raise RequestError(403, "Cross-site requests are blocked.")
        if request.method == "OPTIONS":
            return Response(status=204)
        if request.path not in ("/health", "/api/alerts", "/api/hooks/huggingface"):
            g.session_id, g.session = sessions.get(request.cookies.get(COOKIE))
        return None

    @app.after_request
    def secure(response: Response) -> Response:
        response.headers.update({
            "Content-Security-Policy": CSP, "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        })
        if cors_origins:
            response.vary.add("Origin")
        if origin := cross_origin():
            # No Allow-Credentials: another site can never use a visitor's cookie here.
            response.headers.update({
                "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": f"Content-Type, {KEY_HEADER}, A2A-Version",
                "Access-Control-Max-Age": "600"})
        if "session_id" in g and request.cookies.get(COOKIE) != g.session_id:
            response.set_cookie(COOKIE, g.session_id, httponly=True, samesite="Strict",
                                secure=request.is_secure, max_age=SESSION_SECONDS)
        return response

    @app.errorhandler(RequestError)
    def request_error(error: RequestError) -> tuple[Response, int]:
        return jsonify(error=error.message), error.status

    @app.errorhandler(AgentInputError)
    def agent_error(error: AgentInputError) -> tuple[Response, int]:
        return jsonify(error=str(error)), 400

    @app.errorhandler(OpenRouterError)
    def provider_error(error: OpenRouterError) -> tuple[Response, int]:
        return jsonify(error=str(error)), 502

    def key() -> str | None:
        sent = request.headers.get(KEY_HEADER)
        if sent is not None:
            if not KEY_FORMAT.fullmatch(sent):
                raise RequestError(400, "That does not look like an OpenRouter key. It starts with sk-or-.")
            return sent
        return g.session["key"] or os.getenv("OPENROUTER_API_KEY") or None

    def spend() -> None:
        """Limit provider spending per browser session."""
        calls, now = g.session["calls"], monotonic()
        with g.session["lock"]:
            while calls and now - calls[0] > 3600:
                calls.popleft()
            if len(calls) >= MAX_REVIEWS:
                raise RequestError(429, "Limit of 30 AI requests an hour reached.")
            calls.append(now)

    def run_review(case_id: str, question: str) -> dict:
        if key():
            spend()
        result = crew.review(case_id, question, key())
        metrics.count(f"review.{result['mode']}")
        reviews = g.session["reviews"]
        with g.session["lock"]:
            reviews[result["review_id"]] = result
            while len(reviews) > MAX_REVIEWS:
                del reviews[next(iter(reviews))]
        return result

    @app.get("/")
    def page() -> Response:
        return send_from_directory(folder, "index.html")

    @app.get("/static/<name>")
    def asset(name: str) -> Response:
        return send_from_directory(folder, name)

    @app.get("/health")
    def health() -> Response:
        return jsonify(status="ok")

    @app.get("/api/state")
    def state() -> Response:
        source = "browser" if request.headers.get(KEY_HEADER) else "session" if g.session["key"] else "server" if os.getenv("OPENROUTER_API_KEY") else None
        return jsonify(
            key_source=source, key_mode="header" if header_mode else "session", model=router.model, provider=router.provider,
            agents=[{"id": name, "name": title, "role": role, "uses_ai": ai}
                    for name, (title, role, ai) in AGENTS.items()],
            cases=[evidence_agent(case_id) for case_id in ("INTAKE-01", "INTAKE-02")],
            satellite=scenes.status(),
        )

    @app.post("/api/satellite")
    def segment() -> Response:
        """Run the trained water model on one approved example scene."""
        scene_id = read_text(read_body({"scene_id"}), "scene_id", 20)
        try:
            result = scenes.analyze(scene_id)
        except ModelUnavailable as error:
            raise RequestError(503, str(error)) from None
        except ValueError:
            raise RequestError(404, "Unknown scene.") from None
        metrics.count("satellite.analyzed")
        return jsonify({**result, "status": "RESEARCH_ONLY", "model_source": scenes.source})

    @app.post("/api/key")
    def save_key() -> Response:
        value = read_text(read_body({"key"}), "key", 220)
        if not KEY_FORMAT.fullmatch(value):
            raise RequestError(400, "That does not look like an OpenRouter key. It starts with sk-or-.")
        router.check_key(value)
        if header_mode:
            return jsonify(key_source="browser")
        g.session["key"] = value
        return jsonify(key_source="session")

    @app.delete("/api/key")
    def forget_key() -> Response:
        g.session["key"] = None
        return jsonify(key_source="server" if os.getenv("OPENROUTER_API_KEY") else None)

    @app.post("/api/review")
    def review() -> Response:
        data = read_body({"case_id", "question"})
        return jsonify(run_review(read_text(data, "case_id", 40), read_text(data, "question", 300, required=False)))

    def paid_key() -> str:
        value = key()
        if not value:
            raise RequestError(400, "Add your OpenRouter key first.")
        spend()
        return value

    @app.post("/api/live-test")
    def live_test() -> Response:
        """Order two fixed synthetic facts, to prove the key and the model route work."""
        route = read_body({"route"}).get("route", "strict")
        if route not in ("strict", "free"):
            raise RequestError(400, "Choose the strict or free route.")
        try:
            result = {"status": "PASS", **byok.smoke(paid_key(), route)}
        except ByokFailure as failure:
            result = {"status": "FAIL", "reason": failure.reason, "hint": failure.hint}
        metrics.count(f"live_test.{result['status']}")
        return jsonify(result)

    @app.post("/api/review-focus")
    def review_focus() -> Response:
        """Pick one fixed gap in the public study. No readings are sent."""
        read_body(set())
        path = Path(os.getenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", "outputs/HydroShield-public-study-v5.json"))
        try:
            packet = read_public_indicators(path)
        except (OSError, ValueError):
            raise RequestError(409, "The public study is not available on this server.") from None
        actions = {card["id"]: card["next_action"] for card in packet["indicators"]}
        actions["buoy_transfer"] = "Validate the Queensland forecast on an independent series of turbidity rises."
        result = byok.review_focus(paid_key(), packet["evidence_sha256"])
        metrics.count(f"review_focus.{result['status']}")
        return jsonify({**result, "next_action": actions.get(result["focus"])})

    @app.post("/api/decision")
    def decide() -> Response:
        data = read_body({"review_id", "decision", "reviewer"})
        review_id, reviewer = read_text(data, "review_id", 32), read_text(data, "reviewer", 40)
        if data.get("decision") not in ("APPROVE", "REJECT"):
            raise RequestError(400, "Choose APPROVE or REJECT.")
        if not re.fullmatch(r"[\w .-]+", reviewer):
            raise RequestError(400, "Use letters, numbers, spaces, dots or dashes for the reviewer.")
        with g.session["lock"]:
            result = g.session["reviews"].get(review_id)
            if result is None:
                raise RequestError(404, "This review has expired. Run it again.")
            if result["human_decision"] != "AWAITING":
                raise RequestError(409, "A decision is already recorded for this review.")
            record = {
                "recorded_at_utc": datetime.now(timezone.utc).isoformat(), "reviewer": reviewer,
                "decision": data["decision"], "execution_mode": "LOCAL_SIMULATION",
                **{name: result[name] for name in (
                    "review_id", "case_id", "evidence_sha256", "mode", "action", "hold", "cited")},
            }
            record["record_sha256"] = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
            with ledger_lock, ledger.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record) + "\n")
            result["human_decision"] = data["decision"]
        metrics.count(f"human.{data['decision']}")
        return jsonify(record)

    @app.get("/api/metrics")
    def show_metrics() -> Response:
        return jsonify(metrics.snapshot())

    alerts.register(app, crew, scenes, ledger)
    a2a.register(app, crew, key, spend, run_review)
    hydro_chat.register(app, router, key, spend, metrics.count)
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    from gunicorn.app.base import BaseApplication

    class Server(BaseApplication):
        def load_config(self) -> None:
            # One worker keeps session keys in a single process.
            options = {"bind": os.getenv("HYDROSHIELD_AGENT_BIND", "127.0.0.1:8790"), "workers": 1,
                       "threads": 8, "timeout": 90, "control_socket_disable": True,
                       "worker_tmp_dir": os.getenv("HYDROSHIELD_WORKER_TMP")}
            for name, value in options.items():
                self.cfg.set(name, value)

        def load(self) -> Flask:
            return create_app()

    Server().run()


if __name__ == "__main__":
    main()
