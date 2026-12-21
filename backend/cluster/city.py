"""Local municipal exercises. Durable review receipts are independent of the Redis display cache."""
import json
import os
import time
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.role_routes import own_page, require
from hydroshield import cluster
from hydroshield.roles import Permission
from .db import transaction

DEADLINE = 60  # real seconds on the accelerated exercise clock
PATH = "/demo/cluster/city"


class Acknowledge(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["acknowledge"]
    wave: int = Field(ge=0, le=2**53-1)
    last_wave: int = Field(ge=0, le=2**53-1)


def cache_key():
    return cluster.prefix() + "city:exercise:v1"


def guard(request):
    if os.getenv("HYDROSHIELD_STAGING_ORIGIN") or request.query_params:
        raise HTTPException(400, "Fixed local exercise only.")


def enqueue(wave, now, level, lead):
    # One open review per local utility. Further waves retain the original deadline.
    with transaction() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('hs_city_reviews'))")
        latest = db.execute("SELECT * FROM hs_city_reviews ORDER BY wave DESC LIMIT 1 FOR UPDATE").fetchone()
        if latest and latest["last_wave"] >= wave:
            return
        if latest and latest["ack_at"] is None:
            db.execute("""UPDATE hs_city_reviews SET last_wave=%s, waves=waves+1
                          WHERE wave=%s""", (wave, latest["wave"]))
        else:
            db.execute("""INSERT INTO hs_city_reviews(wave,last_wave,opened,due,level_mm,lead_min)
                          VALUES (%s,%s,%s,%s,%s,%s)""", (wave, wave, now, now + DEADLINE, level, lead))


def escalate(now):
    # The existing alerts worker checks even when every browser is closed.
    with transaction() as db:
        db.execute("""UPDATE hs_city_reviews SET escalated_at=%s
                      WHERE ack_at IS NULL AND escalated_at IS NULL AND due<=%s""", (now, now))


def acknowledge(wave, last_wave, actor, now):
    with transaction() as db:
        receipt = db.execute("""UPDATE hs_city_reviews
            SET ack_at=coalesce(ack_at,%s), actor=coalesce(actor,%s),
                escalated_at=CASE WHEN ack_at IS NULL AND due<=%s
                    THEN coalesce(escalated_at,%s) ELSE escalated_at END
            WHERE wave=%s AND last_wave=%s AND opened<=%s RETURNING *""",
                             (now, actor, now, now, wave, last_wave, now)).fetchone()
        if not receipt:
            raise HTTPException(409, "Review unavailable. Refresh the exercise.")
        return receipt


def register(app):
    @app.get(PATH)
    def read(request: Request):
        guard(request)
        require(request, Permission.VIEW)
        raw = cluster.cache().get(cache_key())
        signal = json.loads(raw) if raw else None
        now = int(time.time())
        if signal and not 0 <= now - signal["at"] < 15:
            signal = None
        with transaction() as db:
            latest = db.execute("SELECT * FROM hs_city_reviews ORDER BY wave DESC LIMIT 1").fetchone()
            totals = db.execute("""SELECT count(*) AS opened, count(ack_at) AS seen,
                count(*) FILTER(WHERE ack_at < due) AS on_time FROM hs_city_reviews""").fetchone()
        return JSONResponse({"exercise": True, "signal": signal, "review": latest, "totals": totals,
                             "now": now}, headers={"Cache-Control": "no-store"})

    @app.post(PATH)
    def confirm(request: Request, body: Acknowledge):
        guard(request)
        own_page(request)
        role = require(request, Permission.ACKNOWLEDGE)
        return JSONResponse(acknowledge(body.wave, body.last_wave, role.value, int(time.time())),
                            headers={"Cache-Control": "no-store"})
