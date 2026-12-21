"""One durable job per submission. Only a worker holding the current lease may publish."""
from uuid import uuid4

from psycopg.types.json import Jsonb

from .db import transaction


def enqueue(db, owner, trace, kind, payload, submission=None):
    job = uuid4().hex
    db.execute("""INSERT INTO hs_jobs(id,owner_id,trace,kind,payload,submission)
                  VALUES(%s,%s,%s,%s,%s,%s)""", (job, owner, trace, kind, Jsonb(payload), submission))
    return {"id": job, "trace": trace, "state": "queued", "url": "/demo/cluster/jobs/" + job}


def claim(kind):
    with transaction() as db:
        db.execute("""UPDATE hs_jobs SET state='failed',error='Retry limit reached'
                      WHERE kind=%s AND state='running' AND attempt>=3 AND lease_until < now()""", (kind,))
        return db.execute("""WITH waiting AS (
            SELECT id FROM hs_jobs WHERE kind=%s AND attempt<3 AND
              (state='queued' OR (state='running' AND lease_until < now()))
            ORDER BY created FOR UPDATE SKIP LOCKED LIMIT 1)
            UPDATE hs_jobs j SET state='running',attempt=attempt+1,lease=%s,
                lease_until=now()+interval '30 seconds',updated=now()
            FROM waiting w WHERE w.id=j.id RETURNING j.*""", (kind, uuid4().hex)).fetchone()


def renew(job):
    with transaction() as db:
        return db.execute("""UPDATE hs_jobs SET lease_until=now()+interval '30 seconds'
              WHERE state='running' AND id=%s AND lease=%s AND lease_until>now()""",
                          (job["id"], job["lease"])).rowcount == 1


def complete(job, result, *, error=None, scene=None):
    with transaction() as db:
        accepted = db.execute("""UPDATE hs_jobs SET state=%s,result=%s,error=%s,updated=now(),lease=NULL
                WHERE id=%s AND lease=%s AND state='running' AND lease_until>now()""",
                ("failed" if error else "succeeded", Jsonb(result), error, job["id"], job["lease"])).rowcount
        if accepted and scene and not error:
            db.execute("""INSERT INTO hs_scenes VALUES(%s,%s,%s)
                         ON CONFLICT(scene) DO UPDATE SET revision=excluded.revision,body=excluded.body""",
                       (scene["scene_id"], job["payload"]["revision"], Jsonb(scene)))
        return bool(accepted)
