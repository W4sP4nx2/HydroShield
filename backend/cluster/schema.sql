CREATE TABLE IF NOT EXISTS hs_jobs (
    id text PRIMARY KEY, owner_id text NOT NULL, trace text NOT NULL, kind text NOT NULL,
    payload jsonb NOT NULL, version integer NOT NULL DEFAULT 1,
    state text NOT NULL DEFAULT 'queued', attempt integer NOT NULL DEFAULT 0,
    lease text, lease_until timestamptz, created timestamptz NOT NULL DEFAULT now(),
    updated timestamptz NOT NULL DEFAULT now(), result jsonb, error text,
    CHECK(state IN ('queued','running','succeeded','failed','expired'))
);
CREATE INDEX IF NOT EXISTS hs_pending ON hs_jobs(kind,created)
    WHERE state IN ('queued','running');
CREATE TABLE IF NOT EXISTS hs_uploads (
    id text PRIMARY KEY, owner_id text NOT NULL, size integer NOT NULL, digest text NOT NULL,
    expires timestamptz NOT NULL DEFAULT now()+interval '5 minutes', state text NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS hs_alerts (
    seq bigserial PRIMARY KEY, scope text NOT NULL, case_id text NOT NULL, revision text NOT NULL,
    step text NOT NULL, actor text NOT NULL, trace text NOT NULL, delivered boolean DEFAULT false,
    UNIQUE(scope,case_id,revision,step)
);
CREATE TABLE IF NOT EXISTS hs_scenes (
    scene text PRIMARY KEY, revision text NOT NULL, body jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS hs_requests (
    seq bigserial PRIMARY KEY, trace text NOT NULL, service text NOT NULL, route text NOT NULL,
    status int NOT NULL, ms int NOT NULL, retries int NOT NULL, at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS hs_recent ON hs_requests(at);

ALTER TABLE hs_jobs ADD COLUMN IF NOT EXISTS submission text;
CREATE UNIQUE INDEX IF NOT EXISTS hs_once ON hs_jobs(owner_id,submission);

-- Internal flood-wave exercise only. No relation to intake holds or dispatch.
CREATE TABLE IF NOT EXISTS hs_city_reviews (
    wave bigint PRIMARY KEY, last_wave bigint NOT NULL, waves integer NOT NULL DEFAULT 1,
    opened bigint NOT NULL, due bigint NOT NULL, level_mm integer NOT NULL,
    lead_min integer NOT NULL CHECK(lead_min IN (0,5,10,15)), escalated_at bigint,
    ack_at bigint, actor text CHECK(actor='operator'),
    CHECK(last_wave >= wave AND waves > 0 AND due > opened),
    CHECK((ack_at IS NULL) = (actor IS NULL) AND ack_at >= opened),
    CHECK(escalated_at >= due)
);
CREATE UNIQUE INDEX IF NOT EXISTS hs_one_open_wave ON hs_city_reviews ((true)) WHERE ack_at IS NULL;
