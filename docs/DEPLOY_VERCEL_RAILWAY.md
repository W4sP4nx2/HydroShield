# Vercel and Railway

The public demo is one product at [hydroshield-demo.vercel.app](https://hydroshield-demo.vercel.app). Vercel runs the dashboard, the review agents and the Hydro chat. Railway runs the FastAPI model and evidence service. Both use only synthetic and public research data. The [endpoint map](ENDPOINTS.md) lists every route.

## Railway

1. Create a service from this repository. Railway reads [railway.json](../railway.json) and builds `backend/Dockerfile`.
2. Attach a volume at `/app/state`. Put the signed release bundle and its model in `/app/release`.
3. Set these variables in Railway:
   - `HYDROSHIELD_RELEASE_HMAC_KEY` matches the signed release bundle.
   - `HYDROSHIELD_API_TOKEN` is the bearer token for the read, evaluation and write routes. Without it, reads and evaluations are open to anyone and most write routes are refused.
   - Keep `HYDROSHIELD_OLLAMA_ENABLED=false` unless Ollama runs in the same container.
4. Check that `GET /health` returns 200.

## Vercel

1. Follow the [release checklist](RELEASE_CHECKLIST.md). Build a fresh bundle with `bash scripts/build_vercel.sh tmp/vercel-$(git rev-parse --short HEAD)` and confirm the project link.
2. Change into the fresh package directory. Run `npx vercel deploy --regions sin1`. Check that both functions report Singapore with `npx vercel inspect <deployment-url>`. Verify the revision, replay and both services. Use `npx vercel deploy --prod --regions sin1` there only after the owner approves that revision.

[deploy/vercel/vercel.json](../deploy/vercel/vercel.json) forwards 12 listed `/edge` paths to Railway. Write routes, reviews and A2A are not forwarded. To use another Railway address, change it there and in `deploy/vercel/api/agents.py`.

Open **Technical settings**, then **API playground**, to call the forwarded routes.

### What the browser keeps

[scripts/static_pages.py](../scripts/static_pages.py) splits the one-file dashboard for the hosted site. The local demo keeps the one file.

| Part | Served by | Kept by the browser |
|---|---|---|
| Styles, scripts, research data and translations, under `/assets` | Vercel's static files | One year. The file name holds a hash of its content, so a change gets a new name |
| The two pages | Vercel's static files | Checked on every visit |
| Sign-in, cases, records, the bell | Python | Never |

The globe picture and the data for Turbidity replay, Review timing and One daily review load when their page first opens ([frontend/demo/late-parts.js](../frontend/demo/late-parts.js)).

To see how much of the plan is used, run `npx vercel billing usage`. Don't point an uptime monitor at `/agents/ready`. It checks the satellite model and used about 0.7 seconds of computing time per call on 17 December 2026. Use `/agents/health` instead.

## Rules

- Never deploy `.env`, real utility data or `HydroShield-data` to a public host.
- Never put `HYDROSHIELD_API_TOKEN` or a provider key in frontend files. Enter the token in the playground when you need it.
- Visitors use their own AI key. A key in the site's environment is ignored, because any visitor could spend its credit.
- To let a few people use your key, set `HYDROSHIELD_ALLOW_SERVER_KEY=1` and a random `HYDROSHIELD_ACCESS_TOKEN` of at least 24 characters. Each AI request then needs the token in an `X-Access-Token` header. The page has no field for it, so this works for API calls only.
- The limits are 20 AI requests an hour for each caller and 100,000 tokens a day. They are kept in memory, so each running copy on Vercel counts on its own. Also set a spending limit at the AI provider.

## No automatic previews

The [vercel.json](../vercel.json) at the top of the repository turns off Vercel's automatic deployment for branch `d`. The public site changes only when its owner approves it and `vercel deploy` runs from a clean copy.

## Public regional board

Anyone can open [Blumenau](https://hydroshield-demo.vercel.app/?region=br&base=0&site=4#indicators), [Chiang Mai](https://hydroshield-demo.vercel.app/?region=th&city=chiang-mai&base=0&site=1#indicators) or [Bangkok](https://hydroshield-demo.vercel.app/?region=th&city=bangkok&base=0&site=1#indicators). Select a city, planning base and numbered place, then choose **Copy view**. The orange line shows straight-line distance. **Flood warning replay** opens historical city results. Changing the replay city leaves the map alone.

Public points come from OpenStreetMap places. The 21 Blumenau numbers refer to neighborhoods and the city center. Municipal samples, live gauges, private case files, Google embed credentials and MCP controls remain local. Terrain is loaded one city at a time from the same site's hashed static assets. The map works without a server key. See [map credits and limits](RIVER_MONITOR.md) for OpenStreetMap, Mapzen and Natural Earth sources.

Build in the project's Python 3.12 environment with the pinned Rust compiler. Set `HYDROSHIELD_ATLAS_INPUTS` to the reviewed public basemap cache, default `tmp/regional-inputs`. The build checks all 160 inputs against the snapshot digest in `scripts/public_atlas.py` before generating a public atlas. Raw inputs and generated assets stay out of Git. A new download may change the geography. Review any differences before changing the digest. A local station pack cannot substitute for this cache.

```bash
export PYTHONPATH=src:.
source .venv/bin/activate
python -m hydroshield.cli.prepare_demo
python -m pytest -q tests/test_public_atlas.py tests/test_hosted_release.py tests/test_railway_public.py
bash scripts/build_vercel.sh tmp/vercel-$(git rev-parse --short HEAD)
```

### Local Railway rehearsal

`bash scripts/build_railway.sh` makes one local Docker image from the same allowlisted public package. It runs Rust geometry tests and checks every distance and bearing again on Linux. It does not contact Railway. Start the rehearsal with a fresh temporary secret and a free loopback port.

```bash
export HYDROSHIELD_JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
docker run --rm -p 127.0.0.1:18876:8080 -e HYDROSHIELD_JWT_SECRET \
  -e HYDROSHIELD_PUBLIC_ORIGIN=http://127.0.0.1:18876 hydroshield-regional:local
unset HYDROSHIELD_JWT_SECRET
```

The [container settings](../deploy/railway/settings.example) are separate from private cluster settings. The launcher accepts one exact HTTPS origin or an explicit loopback test port. It uses `PORT` (default 8080) and an environment-only signing secret. Demo sign-in and renewal are available to visitors. Other writes need a signed, active session and must pass the underlying role checks. Reads and writes have separate per-peer minute limits. Behind a reverse proxy the peer budget can be shared. Sessions are in memory and SQLite records last only for the container's lifetime. The rehearsal does not start the replicated cluster, live monitors, paid providers or edge service. No cloud database, public DNS or paid deployment is required.
