"""Local station cases and signed acknowledgements, independent of exercise decisions."""

import json
import os
import time
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import WatchError

from backend.role_routes import own_page, require
from hydroshield import cluster
from hydroshield.roles import Permission
from .regional_monitor import prefix, present

PATH = "/demo/cluster/regional-water"


class Acknowledge(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    key: Literal["br", "th", "bkk"]
    id: str = Field(pattern=r"^(BR|TH|BKK)-[a-f0-9]{16}$")


def guard(request):
    if os.getenv("HYDROSHIELD_STAGING_ORIGIN") or request.query_params:
        raise HTTPException(400, "Fixed local stations only.")


def response(data):
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


def register(app):
    @app.get(PATH)
    def read(request: Request):
        guard(request)
        require(request, Permission.VIEW)
        store = cluster.cache()
        store.set(prefix() + "view", 1, ex=100)
        raw = store.get(prefix() + "cases")
        now = int(time.time())
        cases = {
            key: present(value, now) for key, value in json.loads(raw or "{}").items()
        }
        for case in cases.values():
            ack = store.get(prefix() + "ack:" + case["id"])
            case["review"] = json.loads(ack)["receipt"] if ack else None
        return response({"now": now, "cases": cases})

    @app.post(PATH)
    def acknowledge(request: Request, body: Acknowledge):
        guard(request)
        own_page(request)
        role = require(request, Permission.ACKNOWLEDGE)
        key = prefix() + "cases"
        ack = prefix() + "ack:" + body.id
        with cluster.cache().pipeline() as pipe:
            try:
                pipe.watch(key, ack)
                raw = json.loads(pipe.get(key) or "{}").get(body.key)
                now = int(time.time())
                case = present(raw, now) if raw else None
                if not case or case["id"] != body.id:
                    raise HTTPException(
                        409, "Station case changed. Review the latest evidence."
                    )
                existing = pipe.get(ack)
                if existing:
                    return response(json.loads(existing)["receipt"])
                receipt = {"id": body.id, "actor": role.value, "at": now}
                pipe.multi()
                pipe.set(
                    ack, json.dumps(dict(receipt=receipt, case=case)), ex=30 * 86400
                )
                pipe.execute()
                return response(receipt)
            except WatchError:
                raise HTTPException(
                    409, "Station case changed. Refresh before signing."
                ) from None
