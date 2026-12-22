"""Flask gateway for the review agents: web page, A2A endpoints, human decision and metrics."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
from collections import Counter, deque
from collections.abc import Callable
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from threading import Lock, Timer
from time import monotonic
from urllib.parse import urlsplit

import httpx
from flask import Flask, Response, g, jsonify, request, send_from_directory
from pydantic import SecretStr

from hydroshield.byok import OpenRouterByok
from hydroshield.events import EventLog, install
from hydroshield.roles import tenant
from hydroshield.sessions import ACCESS, Signer, signing_secret

from backend.signal_cases import SIGNALS

from . import a2a, access, alerts, cards, duty, health, hydro_chat, image_check, live_tests, monitor, instructions, overview, records, roster, runs, sources, team
from .access import current_role
from .cleanup import sweep
from .contracts import AGENTS, ContractError, SatelliteScene, checked
from .crew import AgentInputError, Crew, evidence_agent
from .flow import Flow, RunContext
from .http_input import RequestError, read_body, read_text
from .knowledge import Knowledge
from .limits import Limits
from .openrouter import ProviderError
from .overview import AiUse
from .providers import KEY_HELP, SECONDS, Providers
from .satellite import ModelUnavailable, SatelliteModel
from .settings import ServerKey, env_file, is_public, open_to_others, read_settings
from .shared import VisitorStore, redis_address
from .store import Item, open_store, owner

WATER_CASES = ("INTAKE-01", "INTAKE-02", *SIGNALS)
COOKIE = "hydroshield_agents"
SESSION_ID = re.compile(r"[\w-]{43}")
ACCESS_HEADER = "X-Access-Token"
KEY_HEADERS = ("X-AI-Key", "X-OpenRouter-Key")  # The second is the older name and still works.
SESSION_SECONDS, MAX_SESSIONS = 3600, 200
# Other sites may read and run reviews here, but never record a decision.
CORS_PATHS = {f"/api/{name}" for name in (
    "state", "alerts", "metrics", "satellite", "key", "review", "live-test", "review-focus", "image-check",
    "contracts", "overview", "roster", "hydro/status", "hydro/search", "hydro/chat")}
# Asked for often or before any work, so they never start a session.
POLLED = ("/api/alerts", "/api/cards", "/api/overview", "/api/events", "/api/roles", "/api/roster", "/api/session")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
CSP = (
    "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class Sessions:
    """Keys live in memory only. A restart or one idle hour clears them. Reviews wait in the database."""

    def __init__(self, forget: Callable[[SecretStr], None]) -> None:
        self._items: dict[str, dict] = {}
        self._lock, self._forget, self._timer = Lock(), forget, None

    def _expire(self) -> None:
        now = monotonic()
        for old in [name for name, item in self._items.items() if now - item["seen"] > SESSION_SECONDS]:
            self._remove(old)

    def _remove(self, name: str) -> None:
        if key := self._items.pop(name)["key"]:
            self._forget(key)

    def keep_key(self, session: dict, key: SecretStr | None) -> None:
        """Store or remove a key. A timer also removes it when nobody comes back."""
        with self._lock:
            if session["key"]:
                self._forget(session["key"])
            session["key"] = key
            self._watch()

    def _watch(self) -> None:
        if self._timer is None and any(item["key"] for item in self._items.values()):
            self._timer = Timer(60, self._tick)
            self._timer.daemon = True
            self._timer.start()

    def _tick(self) -> None:
        with self._lock:
            self._timer = None
            self._expire()
            self._watch()

    def peek(self, session_id: str | None) -> dict | None:
        """Return a live session without starting a new one or keeping it alive."""
        with self._lock:
            self._expire()
            return self._items.get(session_id)

    def get(self, session_id: str | None, keep: bool = False) -> tuple[str, dict]:
        """`keep` accepts an ID that another copy of a hosted service gave out. Such a session never holds a key."""
        now = monotonic()
        with self._lock:
            self._expire()
            if session_id not in self._items:
                if len(self._items) >= MAX_SESSIONS:
                    self._remove(min(self._items, key=lambda name: self._items[name]["seen"]))
                if not (keep and session_id and SESSION_ID.fullmatch(session_id)):
                    session_id = secrets.token_urlsafe(32)
                self._items[session_id] = {"key": None}
            self._items[session_id]["seen"] = now
            return session_id, self._items[session_id]


def adk_ready() -> bool:
    """Whether Google ADK is installed. It is not loaded for this."""
    try:
        return find_spec("google.adk") is not None
    except ModuleNotFoundError:
        return False


class Metrics:
    def __init__(self) -> None:
        self._lock = Lock()
        self.counts: Counter[str] = Counter()
        self.latency: deque[int] = deque(maxlen=500)
        self.tokens, self.cost, self.ai = 0, 0.0, None

    def observe(self, event: dict) -> None:
        with self._lock:
            self.counts[f"{event['agent']}.{event['outcome']}"] += 1
            if "latency_ms" in event and not event.get("cached"):
                self.latency.append(event["latency_ms"])
            self.tokens += event.get("tokens") or 0
            self.cost += event.get("cost_usd") or 0
        if event["outcome"] in ("rejected_by_rules", "stopped"):  # The provider answered, but the answer was not used.
            self.ai.failed(event.get("category", "BAD_ANSWER"))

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


def allowed_origins(text: str) -> set[str]:
    """Exact addresses of other sites. A star, a path or an address without its scheme stops the start."""
    found = {name.strip() for name in text.split(",") if name.strip()}
    for name in found:
        parts = urlsplit(name)
        if "*" in name or parts.scheme not in ("http", "https") or not parts.hostname or name != f"{parts.scheme}://{parts.netloc}" or "@" in name:
            raise ValueError("HYDROSHIELD_CORS_ORIGINS must list exact addresses, such as https://example.org, separated by commas.")
        if parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS:
            raise ValueError("HYDROSHIELD_CORS_ORIGINS accepts http only for this computer. Use https for other sites.")
    return found


def create_app(*, transport: httpx.BaseTransport | None = None, vision: httpx.Client | None = None,
               state_dir: Path | None = None, satellite: SatelliteModel | None = None) -> Flask:
    from hydroshield import cluster
    if cluster.enabled():
        cluster.validate(agent=True)
        if os.getenv("HYDROSHIELD_AGENT_KEY_MODE") != "header":
            raise RuntimeError("Replicated agents require visitor scope and header keys")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 8192
    folder = Path(__file__).with_name("static")
    state_dir = Path(state_dir or os.getenv("HYDROSHIELD_AGENT_STATE", "tmp/agents"))
    state_dir.mkdir(parents=True, exist_ok=True)
    sweep(state_dir)
    owned_by = tenant()
    log = app.config["HYDROSHIELD_EVENTS"] = EventLog("agents", owned_by)
    # A hosted site without Postgres can share each visitor's records through Redis.
    address = redis_address() if os.getenv("HYDROSHIELD_AGENT_KEY_MODE") == "header" and not os.getenv("DATABASE_URL") else None
    store, metrics = VisitorStore(state_dir, address) if address else open_store(state_dir), Metrics()
    metrics.ai = AiUse(log)
    settings = read_settings()
    router = Providers(transport, metrics.ai.called, settings)
    sessions = Sessions(router.forget)
    byok = OpenRouterByok(transport)
    extra_hosts = tuple(
        name.strip().lower() for name in os.getenv("HYDROSHIELD_AGENT_ALLOWED_HOSTS", "").split(",") if name.strip())
    # "header": the browser sends its key with each request and this process keeps nothing.
    header_mode = os.getenv("HYDROSHIELD_AGENT_KEY_MODE", "session") == "header"
    own_key = ServerKey(settings, is_public(header_mode, extra_hosts), lambda name, key: router.describe(key)["provider"] == name)
    router.on_spend = own_key.used
    if own_key.unknown:
        log.add("settings", "KEY_NOT_RECOGNISED", level="WARNING", reason=own_key.unknown)
    if open_to_others(env_file()):
        log.add("settings", "ENV_FILE_OPEN", level="WARNING")
    if cluster.enabled():
        from backend.cluster.scenes import SavedScenes
        scenes = SavedScenes()
    else:
        scenes = satellite or SatelliteModel()
    # Exact addresses only. Empty, the default, keeps the service same-origin.
    cors_origins = allowed_origins(os.getenv("HYDROSHIELD_CORS_ORIGINS", ""))
    limits = Limits(owned_by, store.link) if isinstance(store, VisitorStore) else Limits(owned_by)
    if cluster.enabled():
        from redis import RedisError
        limits = Limits(owned_by, lambda: (cluster.cache(), (RedisError, OSError)))
    library = Knowledge(tenant=owned_by)
    crew = Crew(router, vision=vision, satellite=scenes, observe=metrics.observe)
    flow = app.config["HYDROSHIELD_RUNS"] = Flow(crew, store, library, log=log)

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
        if request.method not in ("GET", "HEAD", "OPTIONS") and not origin and ACCESS in request.cookies:
            raise RequestError(403, "A signed-in request must name the page it comes from.")  # A browser always does.
        if request.method == "OPTIONS":
            return Response(status=204)
        if cluster.enabled() and request.path not in ("/health", "/ready"):
            import hmac
            if not hmac.compare_digest(request.headers.get("X-HS-Proxy", ""), os.environ["HYDROSHIELD_PROXY_KEY"]):
                raise RequestError(403, "Use the HydroShield gateway.")
        if request.path in POLLED:
            g.session = sessions.peek(request.cookies.get(COOKIE))
        elif request.path not in ("/health", "/ready", "/api/hooks/huggingface"):
            g.session_id, g.session = sessions.get(request.cookies.get(COOKIE), keep=header_mode)
        return None

    if isinstance(store, VisitorStore):
        store.attach(app, lambda: g.get("session_id") or request.cookies.get(COOKIE), owned_by)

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
                "Access-Control-Allow-Headers": f"Content-Type, {', '.join(KEY_HEADERS)}, A2A-Version",
                "Access-Control-Max-Age": "600"})
        if "session_id" in g and request.cookies.get(COOKIE) != g.session_id:
            response.set_cookie(COOKIE, g.session_id, httponly=True, samesite="Strict",
                                secure=request.is_secure, max_age=SESSION_SECONDS)
        return response

    @app.errorhandler(RequestError)
    def request_error(error: RequestError) -> tuple[Response, int]:
        reply = jsonify(error=error.message)
        if error.retry_after:
            reply.headers["Retry-After"] = str(error.retry_after)
        return reply, error.status

    @app.errorhandler(AgentInputError)
    def agent_error(error: AgentInputError) -> tuple[Response, int]:
        return jsonify(error=str(error)), 400

    @app.errorhandler(ContractError)
    def contract_error(error: ContractError) -> tuple[Response, int]:
        metrics.count("handoff.rejected")
        log.add("handoff", "REJECTED", level="ERROR", reason=error.contract)
        return jsonify(error=str(error), contract=error.contract), 500

    @app.errorhandler(ProviderError)
    def provider_error(error: ProviderError) -> tuple[Response, int]:
        return jsonify(error=str(error)), 502

    def scope() -> str:
        """Who a record belongs to. Visitors to a hosted site never see or clear each other's cards."""
        if not header_mode:
            return owner(owned_by, "local")
        visitor = g.get("session_id") or request.cookies.get(COOKIE) or ""
        return owner(owned_by, hashlib.sha256(visitor.encode()).hexdigest()[:16])

    def sent_key() -> SecretStr | None:
        return next((SecretStr(request.headers[name]) for name in KEY_HEADERS if name in request.headers), None)

    def found_key() -> tuple[str, SecretStr | None]:
        """Where the key of this request comes from: the request, the browser session, the environment or nowhere."""
        sent = sent_key()
        if sent is not None:
            if router.find(sent) is None:
                raise RequestError(400, KEY_HELP)
            return "browser", sent
        if g.session and g.session["key"]:
            return "session", g.session["key"]
        value = own_key.key(request.headers.get(ACCESS_HEADER))
        return ("server" if value else "none"), value

    def key() -> SecretStr | None:
        return found_key()[1]

    def spend() -> None:
        """Limit AI requests for each visitor and for the whole tenant."""
        limits.spend("ai", g.session_id)
        own_key.spend(key(), request.remote_addr or "")

    def run_review(case_id: str, question: str, trace_id: str | None = None, engine: str = "langgraph") -> dict:
        """Start a run, or continue one from its last finished step."""
        if engine == "adk" and not adk_ready():
            raise RequestError(503, "Google ADK is not installed here. Use LangGraph.")
        if key():
            spend()
        request_id = request.headers.get("X-Request-ID") if cluster.enabled() else None
        value = key()
        context = RunContext(scope(), value, question, current_role(), request_id=request_id or None,
                             deadline=monotonic() + (router.seconds(value) if value else SECONDS))
        if engine == "adk":
            from .adk_engine import review as adk_review  # Only here, so that a LangGraph run never waits for it.

            result = adk_review(flow, case_id, context)
        else:
            result = flow.resume(trace_id, context) if trace_id else flow.start(case_id, context)
        metrics.count(f"review.{result['mode']}")
        if card := cards.concern_card(result, datetime.now(UTC).isoformat(), owned_by):
            store.append(scope(), Item("card", card["id"], card))
        return result

    @app.get("/")
    def page() -> Response:
        return send_from_directory(folder, "index.html")

    @app.get("/static/<name>")
    def asset(name: str) -> Response:
        return send_from_directory(folder, name)

    @app.get("/api/state")
    def state() -> Response:
        source, value = found_key()
        return jsonify(
            key_source=None if source == "none" else source, key_mode="header" if header_mode else "session",
            **router.describe(value), providers=router.options(),
            agents=[{"id": name, "name": title, "role": role, "uses_ai": ai}
                    for name, (title, role, ai) in AGENTS.items()],
            cases=[evidence_agent(case_id) for case_id in WATER_CASES],
            engines={"langgraph": True, "adk": adk_ready()},
            live_steps=not header_mode and not isinstance(store, VisitorStore),  # Hosted records are saved when a request ends.
            satellite=scenes.status(), camera_model_host=crew.camera_host, exports=not header_mode, records_note=health.records_note(store, header_mode),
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
        return jsonify(checked(SatelliteScene, {**result, "status": "RESEARCH_ONLY", "model_source": scenes.source}))

    @app.post("/api/key")
    def save_key() -> Response:
        value = SecretStr(read_text(read_body({"key"}), "key", 220))
        if router.find(value) is None:
            raise RequestError(400, KEY_HELP)
        router.check_key(value)
        if header_mode:
            return jsonify(key_source="browser", **router.describe(value))
        sessions.keep_key(g.session, value)
        return jsonify(key_source="session", **router.describe(value))

    @app.delete("/api/key")
    def forget_key() -> Response:
        if sent := sent_key():
            router.forget(sent)
        sessions.keep_key(g.session, None)
        return jsonify(key_source="server" if key() else None)

    @app.post("/api/review")
    def review() -> Response:
        data = read_body({"case_id", "question", "engine"})
        engine = data.get("engine", "langgraph")
        if engine not in ("langgraph", "adk"):
            raise RequestError(400, "Choose the engine langgraph or adk.")
        return jsonify(run_review(read_text(data, "case_id", 40), read_text(data, "question", 300, required=False), engine=engine))

    def paid_key() -> SecretStr:
        value = key()
        if not value:
            raise RequestError(400, "Add your OpenRouter, Gemini or Groq key first.")
        spend()
        return value

    @app.get("/api/metrics")
    def show_metrics() -> Response:
        return jsonify(metrics.snapshot())

    live_tests.register(app, router, byok, paid_key, metrics.count)
    image_check.register(app, router, scenes, paid_key, metrics.count)
    watch = alerts.Alerts(state_dir, store)
    alerts.register(app, crew, scenes, watch, scope, store, owned_by)
    access.register(app, Signer(owned_by, signing_secret()), header_mode, metrics.count)
    handovers = monitor.register(app, store, scope)
    talk = team.register(app, store, scope, handovers, duty.view)
    duty.register(app, store, flow, scope, metrics.count, lambda: limits.spend("decision", g.session_id))
    instructions.register(app)
    roster.register(app)
    waiting = cards.register(app, watch, crew, scenes, store, scope, owned_by, metrics.count, handovers)
    overview.register(app, log, metrics.ai, metrics.counts, [router.answers, crew.cache.kept, flow.cache.kept], store, owned_by, scope, lambda: (found_key()[0], own_key.mode),
                      lambda: sum(evidence_agent(name)["state"] == "HELD" for name in WATER_CASES) + len(scenes.config["scenes"]), waiting)
    records.register(app, store, flow, scope, owned_by, header_mode, metrics.count, lambda: limits.spend("decision", g.session_id))
    runs.register(app, store, scope, run_review, metrics.count)
    a2a.register(app, crew, key, spend, run_review, talk)
    outside = sources.Tools(store, library)
    hydro_chat.register(app, router, key, spend, metrics.count, crew.ai, library, lambda question: outside.offered(question, scope(), current_role()))
    health.register(app, crew, scenes, library, store)
    return app


def main() -> None:
    install()
    from gunicorn.app.base import BaseApplication
    from gunicorn.glogging import Logger

    class OneLog(Logger):
        """Gunicorn writes through our filter too, instead of its own output."""

        def setup(self, cfg) -> None:
            self.error_log.propagate = True
            self.error_log.setLevel(logging.INFO)

    class Server(BaseApplication):
        def load_config(self) -> None:
            # One worker keeps session keys in a single process.
            options = {"bind": os.getenv("HYDROSHIELD_AGENT_BIND", "127.0.0.1:8790"), "workers": 1, "logger_class": OneLog,
                       "threads": 8, "timeout": 90, "control_socket_disable": True,
                       "worker_tmp_dir": os.getenv("HYDROSHIELD_WORKER_TMP")}
            for name, value in options.items():
                self.cfg.set(name, value)

        def load(self) -> Flask:
            return create_app()

    Server().run()


if __name__ == "__main__":
    main()
