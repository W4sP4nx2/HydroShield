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
