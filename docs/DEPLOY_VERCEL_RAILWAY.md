# Hosting HydroShield on Railway and Vercel

This setup deploys only synthetic and public research fixtures:

- **Backend (Railway):** FastAPI + ONNX Runtime + embedded Qdrant via `railway.json` and [backend/Dockerfile](../backend/Dockerfile).
- **Frontend (Vercel):** Static dashboard in [frontend/demo](../frontend/demo) via [frontend/demo/vercel.json](../frontend/demo/vercel.json), proxying `/edge/*` requests to Railway.

## 1. Deploy the backend on Railway

1. Create a Railway service from this repository. Railway reads [railway.json](../railway.json) and builds `backend/Dockerfile`.
2. Attach a persistent volume mounted at `/app/state` (and optionally `/app/release` if you upload your signed release bundle and `yolo11n_seg_water_v3.onnx` there).
3. Set environment variables in Railway:
   - `HYDROSHIELD_API_TOKEN`: bearer token for authenticated `POST` routes
   - `HYDROSHIELD_RELEASE_HMAC_KEY`: HMAC key matching your signed `release_bundle.json`
   - Keep `HYDROSHIELD_OLLAMA_ENABLED=false` unless Ollama runs inside the same container.
4. Confirm `GET /health` returns `200 OK` on your generated `*.up.railway.app` domain.

## 2. Deploy the frontend on Vercel

1. In [frontend/demo/vercel.json](../frontend/demo/vercel.json), replace `REPLACE-WITH-YOUR-RAILWAY-DOMAIN.up.railway.app` with your Railway service domain.
2. Create a Vercel project from this repository with **Root Directory** set to `frontend/demo` and **Framework Preset** set to `Other` (no build step needed).
3. Deploy and open **Technical settings → API playground** to test `POST /edge/v1/cases/evaluate` and `POST /edge/v1/evidence/search` through the `/edge/*` proxy.

## Security and scope rules

- Never deploy `.env`, real utility/SCADA data, or `HydroShield-data` to public cloud hosts.
- Never put `HYDROSHIELD_API_TOKEN` or provider keys in frontend files; enter the bearer token only at runtime in the API playground if needed.
