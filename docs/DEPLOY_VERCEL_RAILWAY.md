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

1. Run `bash scripts/build_vercel.sh`. It collects the files into `tmp/vercel-demo` and checks them for keys.
2. Deploy from that folder with `npx vercel deploy --prod`.

[deploy/vercel/vercel.json](../deploy/vercel/vercel.json) forwards 12 listed `/edge` paths to Railway. Write routes, reviews and A2A are not forwarded. To use another Railway address, change it there and in `deploy/vercel/api/agents.py`.

Open **Technical settings**, then **API playground**, to call the forwarded routes.

## Rules

- Never deploy `.env`, real utility data or `HydroShield-data` to a public host.
- Never put `HYDROSHIELD_API_TOKEN` or a provider key in frontend files. Enter the token in the playground when you need it.
- Visitors use their own OpenRouter key. Do not add a server key, because any visitor could spend its credit.
