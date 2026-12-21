"""The replicated dashboard. All mutations still use signed roles and origin checks."""
from hashlib import sha256
import hmac
import os
import re
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg import Error
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError

from hydroshield import cluster
from hydroshield.roles import Permission, tenant
from hydroshield.sessions import ACCESS, SignInOff
from backend.role_routes import require, own_page
from . import objects, jobs
from .db import transaction


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["rust", "ml"]
    upload: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    scene: Literal["SAT-01", "SAT-02"] | None = None


def admission(request):
    # Protected staging must have a second, independent ingress credential and an exact HTTPS origin.
    site = os.getenv("HYDROSHIELD_STAGING_ORIGIN")
    key = os.getenv("HYDROSHIELD_STAGING_KEY", "")
    return bool(site and site.startswith("https://") and len(key) >= 32
                and str(request.base_url).rstrip("/") == site
                and hmac.compare_digest(request.headers.get("x-hs-admission", ""), key))


def owner(request):
    require(request, Permission.MCP)
    claims = request.app.state.sessions.signer.read(request.cookies.get(ACCESS))
    if not claims:
        raise HTTPException(401)
    return sha256(f"{tenant()}:{claims.sid}".encode()).hexdigest()


def budget(identity, bucket, limit):
    db = cluster.cache()
    now = db.time()[0]
    key = f"{cluster.prefix()}budget:{bucket}:{identity}:{now//60}"
    with db.pipeline() as pipe:
        used = pipe.incr(key).expire(key, 61).execute()[0]
    if used > limit:
        raise HTTPException(429, "Request limit reached", headers={"Retry-After": str(60 - now % 60)})


def register(app):
    from . import city, regional_api
    city.register(app)
    regional_api.register(app)

    @app.middleware("http")
    async def guard(request, call_next):
        path = request.url.path
        if path in ("/ready", "/health"):
            return await call_next(request)
        if not hmac.compare_digest(request.headers.get("x-hs-proxy", ""), os.environ["HYDROSHIELD_PROXY_KEY"]):
            return JSONResponse({"detail": "Use the HydroShield gateway."}, 403)
        request.state.staging_member = admission(request)
        if os.getenv("HYDROSHIELD_STAGING_ORIGIN") and not request.state.staging_member:
            return JSONResponse({"detail": "Invitation required."}, 403)
        request.state.trace = request.headers.get("x-request-id", "")
        try:
            sessions = request.app.state.sessions
            claims = sessions.signer.read(request.cookies.get(ACCESS))
            if claims and not sessions.active(claims) and not path.startswith("/demo/session"):
                return JSONResponse({"detail": "Sign in again."}, 401)
            if request.method == "POST" and path.startswith(("/demo/plugins/", "/demo/cluster/")) and claims:
                try:
                    budget(claims.sid, "actions", 60)
                    budget("all", "actions", 600)
                except HTTPException as error:
                    return JSONResponse({"detail": error.detail}, error.status_code, headers=error.headers)
            response = await call_next(request)
        except (RedisError, SignInOff, Error):
            return JSONResponse({"detail": "Shared storage unavailable."}, 503, headers={"Retry-After": "2"})
        response.headers["X-HS-Route"] = getattr(request.scope.get("route"), "path", "other")
        return response

    @app.get("/demo/cluster")
    def overview(request: Request):
        with transaction() as db:
            metrics = db.execute("""SELECT count(*) AS rpm, coalesce(percentile_disc(.95)
                WITHIN GROUP(ORDER BY ms),0) AS p95,count(*) FILTER(WHERE status>=500) AS errors,
                count(*) FILTER(WHERE status=429) AS limited,coalesce(sum(retries),0) AS retries
                FROM hs_requests WHERE at>now()-interval '1 minute'""").fetchone()
            queue = db.execute("""SELECT count(*) FILTER(WHERE state='queued') AS waiting,
                count(*) FILTER(WHERE state='running') AS running,count(*) FILTER(WHERE state='failed') AS failed,
                coalesce(extract(epoch FROM now()-min(created) FILTER(WHERE state='queued'))::int,0) AS oldest
                FROM hs_jobs""").fetchone()
            alerts = db.execute("SELECT count(*) AS n FROM hs_alerts WHERE NOT delivered").fetchone()["n"]
        cache = cluster.cache()
        ready = cache.get(cluster.prefix() + "ready")
        workers = {name: cache.ttl(cluster.prefix() + "worker:" + name) for name in ("rust", "ml", "alerts")}
        return dict(ready=len(ready.split(b",")) if ready else 0, workers=workers, metrics=metrics,
                    queue=queue, pending_alerts=alerts)

    @app.get("/demo/cluster/river/{mode}")
    def river_snapshot(request: Request, mode: Literal["public", "demo", "gap"]):
        from .river import current
        if request.query_params or os.getenv("HYDROSHIELD_STAGING_ORIGIN"):
            raise HTTPException(400, "Fixed local river feeds only.")
        require(request, Permission.VIEW)
        return JSONResponse(current(mode), headers={"Cache-Control": "no-store"})

    @app.get("/demo/cluster/events")
    def events(request: Request):
        require(request, Permission.LOGS)
        with transaction() as db:
            return db.execute("""SELECT trace,service,route,status,ms,retries,at FROM hs_requests
                               ORDER BY seq DESC LIMIT 30""").fetchall()

    @app.post("/demo/cluster/uploads")
    def grant(request: Request):
        own_page(request)
        who = owner(request)
        budget(who, "upload", 5)
        return objects.grant(who)

    @app.post("/demo/cluster/jobs", status_code=202)
    def submit(request: Request, data: Submission):
        own_page(request)
        who = owner(request)
        key = request.headers.get("Idempotency-Key")
        if key is not None and not re.fullmatch("[0-9a-f-]{32,36}", key):
            raise HTTPException(422, "Invalid submission key.")
        with transaction() as db:
            if key:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (who + key,))
                existing = db.execute("""SELECT id,trace,state,kind,payload,result,error FROM hs_jobs
                                         WHERE owner_id=%s AND submission=%s""", (who, key)).fetchone()
                if existing:
                    existing_payload = existing.pop("payload")
                    if (data.kind, data.scene, data.upload) != (
                            existing["kind"], existing_payload.get("scene"), existing_payload.get("key")):
                        raise HTTPException(409, "This request already has different inputs.")
                    return {**existing, "url": "/demo/cluster/jobs/" + existing["id"]}
            if data.kind == "ml":
                from .scenes import revision, SavedScenes
                model = SavedScenes()
                if data.upload or data.scene not in model.config["scenes"]:
                    raise HTTPException(422, "Choose a registered scene.")
                payload = {"scene": data.scene, "revision": revision(model.config, data.scene)}
            else:
                if data.scene:
                    raise HTTPException(422)
                if data.upload and not db.execute("""UPDATE hs_uploads SET state='accepted'
                       WHERE id=%s AND owner_id=%s AND expires>now() AND size=%s AND digest=%s AND state='stored'""",
                       (data.upload, who, objects.SIZE, objects.DIGEST)).rowcount:
                    raise HTTPException(409, "No matching verified upload.")
                payload = {"width": 60, "key": data.upload, "digest": objects.DIGEST if data.upload else objects.SMALL_DIGEST}
            return jobs.enqueue(db, who, request.state.trace, data.kind, payload, key)

    @app.get("/demo/cluster/jobs/{job_id}")
    def status(request: Request, job_id: str):
        who = owner(request)
        with transaction() as db:
            found = db.execute("""SELECT id,kind,state,attempt,trace,result,error FROM hs_jobs
                                  WHERE id=%s AND owner_id=%s""", (job_id, who)).fetchone()
        if not found:
            raise HTTPException(404)
        return found
