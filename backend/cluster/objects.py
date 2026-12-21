"""Loopback object store for registered, anonymous HSR1 input. No case material or arbitrary files."""
from hashlib import sha256
from pathlib import Path
import os
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .db import transaction

# The bundled fixture can be generated without uploading any user data.
SIZE = 8 * 1024 * 1024
DIGEST = sha256(bytes([2]) * SIZE).hexdigest()
SMALL_DIGEST = sha256(bytes([2]) * 65536).hexdigest()
MIME = "application/octet-stream"


def root():
    folder = Path(os.environ["HYDROSHIELD_OBJECTS"])
    folder.mkdir(mode=0o700, exist_ok=True, parents=True)
    return folder


def object_path(key):
    if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
        raise HTTPException(404)
    return root() / key


def verified(key):
    data = object_path(key).read_bytes()
    if len(data) != SIZE or sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unregistered batch")
    return data


def grant(owner):
    # Random single-use capability, with only a fingerprint in the database and object paths.
    token = uuid4().hex + uuid4().hex
    key = sha256(token.encode()).hexdigest()[:32]
    with transaction() as db:
        db.execute("INSERT INTO hs_uploads(id,owner_id,size,digest) VALUES(%s,%s,%s,%s)",
                   (key, owner, SIZE, DIGEST))
    return {"id": key, "path": "/batch/" + token, "size": SIZE, "digest": DIGEST}


def service():
    app = FastAPI(docs_url=None, openapi_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.add_middleware(CORSMiddleware, allow_methods=["PUT"], allow_headers=["content-type"],
                       allow_origins=["http://localhost:8870", "http://127.0.0.1:8870"])

    @app.put("/batch/{token}")
    async def upload(token: str, request: Request):
        import asyncio
        key = sha256(token.encode()).hexdigest()[:32]
        if request.headers.get("content-type") != MIME or request.headers.get("content-length") != str(SIZE):
            raise HTTPException(422, "Use the registered binary batch.")
        with transaction() as db:
            if not db.execute("""UPDATE hs_uploads SET state='writing'
                  WHERE id=%s AND state='pending' AND expires>now()""", (key,)).rowcount:
                raise HTTPException(409, "Upload grant expired or used.")
        digest, total = sha256(), 0
        # Files remain private and unreadable to workers until validated and committed.
        async with asyncio.timeout(45):
            with object_path(key).open("xb") as out:
                async for chunk in request.stream():
                    total += len(chunk)
                    if total > SIZE:
                        raise HTTPException(413)
                    out.write(chunk)
                    digest.update(chunk)
        if total != SIZE or digest.hexdigest() != DIGEST:
            raise HTTPException(422, "Unregistered batch.")
        object_path(key).chmod(0o400)
        with transaction() as db:
            if not db.execute("""UPDATE hs_uploads SET state='stored'
                 WHERE id=%s AND state='writing' AND expires>now() AND size=%s AND digest=%s""",
                 (key, total, digest.hexdigest())).rowcount:
                raise HTTPException(409, "Grant expired.")
        return Response(status_code=204)

    return app


def expire():
    with transaction() as db:
        rows = db.execute("""UPDATE hs_uploads SET state='expired' WHERE state IN ('pending','writing','stored')
                           AND expires<now()-interval '1 minute' RETURNING id""").fetchall()
        for row in rows:
            # Retire abandoned objects outside the active namespace.
            item = object_path(row["id"])
            if item.exists():
                folder = root() / "expired"
                folder.mkdir(mode=0o700, exist_ok=True)
                item.rename(folder / item.name)
