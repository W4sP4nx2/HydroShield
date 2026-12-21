"""Independent ML, native replay and alert consumers. No provider keys or human authority."""
import json
import os
import sys
from threading import Event, Thread
import time
from uuid import uuid4

from psycopg import OperationalError
from redis.exceptions import ConnectionError as CacheConnectionError, TimeoutError as CacheTimeout

from hydroshield import cluster
from . import jobs, objects
from .db import transaction


def native(job):
    from hydroshield.evaluation import replay_worker as rust
    payload = job["payload"]
    expected = objects.DIGEST if payload.get("key") else objects.SMALL_DIGEST
    if payload["digest"] != expected or not rust.available():
        raise ValueError("Unverified native input or build")
    flags = objects.verified(payload["key"]) if payload.get("key") else bytes([2]) * 65536
    result = rust.windows(flags, payload["width"])
    if result.count(2) != len(flags) - payload["width"] + 1:
        raise ValueError("Parity error")
    return {"windows": len(result), "width": payload["width"], "protocol": "HSR1"}


def infer(model, payload):
    from .scenes import revision
    name = payload["scene"]
    if payload["revision"] != revision(model.config, name):
        raise ValueError("Scene changed")
    # Only the checked, local copy may enter this trial.
    scene = {**model._run(name, None), "source_notice": ""}
    if scene["evidence_sha256"] != model.config["scenes"][name] or scene["scene_id"] != name:
        raise ValueError("Unverified result")
    return scene


def run(job, model):
    stop = Event()

    def extend():
        while not stop.wait(8):
            if not jobs.renew(job):
                return

    keeper = Thread(target=extend, daemon=True)
    keeper.start()
    try:
        if job["version"] != 1:
            raise ValueError("Unsupported job")
        scene = infer(model, job["payload"]) if job["kind"] == "ml" else None
        result = ({"scene": scene["scene_id"], "hold": True, "ms": scene["latency_ms"]}
                  if scene else native(job))
        accepted = jobs.complete(job, result, scene=scene)
        status = "succeeded" if accepted else "stale"
    except (ValueError, OSError, RuntimeError, KeyError, TypeError):
        jobs.complete(job, None, error="Worker validation or calculation failed")
        status = "failed"
    finally:
        stop.set()
        keeper.join(timeout=2)
    print(json.dumps({"service": job["kind"], "job": job["id"], "trace": job["trace"],
                      "attempt": job["attempt"], "status": status}), flush=True)


def seed(model):
    from .scenes import revision, SavedScenes
    saved = SavedScenes().scenes()
    for name in model.scenes():
        if name not in saved:
            with transaction() as db:
                if not db.execute("""SELECT 1 FROM hs_jobs WHERE kind='ml' AND payload->>'scene'=%s
                               AND state IN ('queued','running')""", (name,)).fetchone():
                    jobs.enqueue(db, "system", uuid4().hex, "ml",
                                 {"scene": name, "revision": revision(model.config, name)})


def main(kind):
    if not cluster.enabled() or not os.getenv("DATABASE_URL"):
        raise RuntimeError("The worker needs a shared database")
    cluster.cache().ping()
    model = store = deliver = None
    if kind == "ml":
        from backend.agents.satellite import SatelliteModel
        model = SatelliteModel()
        if not (model.folder / "model.onnx").is_file() or not model.scenes():
            raise RuntimeError("Pinned local scenes and model required")
        model.config["hugging_face"] = {"repo_id": ""}
        model._load()
        seed(model)
    elif kind == "rust":
        from hydroshield.evaluation.replay_worker import available
        if not available():
            raise RuntimeError("Build the pinned worker first")
        from .river import supervise
        Thread(target=supervise, name="river-monitor", daemon=True).start()
        if not os.getenv("HYDROSHIELD_STAGING_ORIGIN"):
            from .regional_monitor import supervise as regional_monitor
            Thread(target=regional_monitor, name="regional-water", daemon=True).start()
            from .city_monitor import supervise as city_monitor
            Thread(target=city_monitor, name="city-exercise", daemon=True).start()
    elif kind == "alerts":
        from backend.agents.store import PostgresStore
        from .outbox import deliver
        store = PostgresStore(os.environ["DATABASE_URL"])
    else:
        raise ValueError("Unknown worker")
    consume(kind, model, store, deliver)


def consume(kind, model, store, deliver):
    # Retain the native monitor and loaded models across transient store outages.
    # A failed write is never replayed here. Job leases and the outbox own recovery.
    heartbeat = expire_at = idle = 0
    while True:
        try:
            now = time.monotonic()
            if now >= heartbeat:
                cluster.cache().set(cluster.prefix() + "worker:" + kind, int(time.time()), ex=40)
                if kind == "alerts" and not os.getenv("HYDROSHIELD_STAGING_ORIGIN"):
                    from .city import escalate
                    escalate(int(time.time()))
                heartbeat = now + 5
            if store:
                if now >= expire_at:
                    objects.expire()
                    expire_at = now + 60
                busy = bool(deliver(store))
            else:
                job = jobs.claim(kind)
                busy = bool(job)
                if job:
                    run(job, model)
            if busy:
                idle = 0
                continue
            idle += 1
            time.sleep(0.5 if idle < 20 else 1.5)
        except (OperationalError, CacheConnectionError, CacheTimeout) as exc:
            print(json.dumps({"service": kind, "storage": type(exc).__name__}), flush=True)
            heartbeat = 0
            time.sleep(2)


if __name__ == "__main__":
    main(sys.argv[1])
