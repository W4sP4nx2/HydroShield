# HydroShield endpoints

Status codes are from live calls on 16 December 2026 at about 18:45 UTC. "Key" means the caller's own OpenRouter, Gemini or Groq key in the `X-AI-Key` header. The older `X-OpenRouter-Key` name still works. The key format picks the provider, and a key is only sent to the company that issued it.

You can try these routes in the [API playground](https://hydroshield-demo.vercel.app/#playground), grouped by building block. It leaves out routes that record a decision or need a case ID in the path.

## Public demo on Vercel

Base address: `https://hydroshield-demo.vercel.app`. On your computer the same paths work at `http://127.0.0.1:8765`.

| Building block | Method and path | Needs | Live status |
| --- | --- | --- | --- |
| Dashboard | `GET /` | Nothing | 200 |
| Dashboard | `GET /intake-rehearsal` | Nothing | 200 |
| Health | `GET /health` and `GET /agents/health` | Nothing | 200 |
| Readiness | `GET /ready` and `GET /agents/ready` | Nothing | 200, or 503 when a required part is down |
| Dashboard health (older address) | `GET /api/health` (Vercel only) | Nothing | 200 |
| Intake cases | `GET /demo/intake/state` | Session cookie from opening the page | 200 in the page, 401 without |
| River gauges | `GET /demo/research/hackberry-bay` and `savages-crossing` | Session cookie from opening the page | 401 without, not called with it |
| Intake cases | `POST /demo/intake/cases/{case_id}/acknowledge` | Same site and session | Works in the page |
| Intake cases | `POST /demo/intake/cases/{case_id}/handoff` | Same site and session | Works in the page |
| Model service health | `GET /edge/health` and `GET /edge/ready` (from Railway) | Nothing | 200 |
| Camera model status | `GET /edge/v1/vision/readiness` (from Railway) | Nothing | 200 |
| Camera model scores | `GET /edge/v1/vision/metrics` and `target-metrics` | Nothing | 404, no scores in this release |
| System and research (from Railway) | `GET /edge/v1/system/status`, `/edge/v1/research/runs`, `/edge/v1/research/satellite-context` | Nothing | 200, 200 and 503 (not set up) |
| Cases and policy RAG (from Railway) | `POST /edge/v1/cases/evaluate`, `/edge/v1/evidence/search`, `/edge/v1/evidence/brief` | Nothing | 403, the synthetic station is not in Railway's release |
| Camera images (from Railway) | `POST /edge/v1/vision/analyze` | Nothing | Needs a registered image |
| Agents | `GET /agents/api/state` | Nothing | 200 |
| Agents | `GET /agents/api/metrics` | Nothing | 200 |
| System overview | `GET /agents/api/overview` | Nothing | 200. Counts since the last restart, and agent runs today |
| Event log | `GET /agents/api/events` and `GET /demo/events`, with `level`, `block` and `trace_id` filters | Supervisor, or Energy and control | 403 for other roles |
| Action cards | `GET /agents/api/cards` | Nothing | 200 |
| Alerts follow the intake page | `POST /agents/api/intake` with `case_id` and `step` | Operator to acknowledge, supervisor to refer | 200, or 403 for other roles. It never ends a hold |
| Action cards | `POST /agents/api/cards/ack` with `card_id` | Same site | Closes a card to review or for information. 409 for a card to decide. The hold stays |
| Record log | `GET /agents/api/exports/verify`, optionally with `rows` and `sha256` from an earlier check | Nothing | 200 |
| Record log | `GET /agents/api/exports/receipts` and `handoffs`, with `format=csv` or `json`, `from` and `to` dates | Export token on a hosted site | 403 there until a token is set |
| Run history | `GET /agents/api/runs` and `/agents/api/runs/{trace_id}` (plan, steps, sources, tokens) | Nothing | After the next update |
| Run history | `POST /agents/api/runs/{trace_id}/resume` with `question` (continue a stopped run, or open one for a decision) | A run from this session | After the next update |
| Run history | `POST /agents/api/runs/{trace_id}/label` with `label`, `reason` and `note` | A run from this session. Operator, analyst or supervisor | After the next update |
| Agents | `GET /agents/api/handovers` (notes about handoffs and decisions) | Nothing | After the next update |
| Roles | `GET /demo/roles` and `GET /agents/api/roles` (the same table, your role and the tenant) | Nothing | After the next update |
| Sign-in | `POST /demo/session` with `account`, such as `demo-operator`. `POST /demo/session/renew`. `DELETE /demo/session` | Same site | After the next update |
| Account | `GET /demo/account`, `PUT /demo/account` with `display_name`, `language` and `notifications`, `DELETE /demo/account` | Signed in. Changes: same site | After the next update |
| Typed messages | `GET /agents/api/contracts` and `/agents/api/contracts/{name}` (JSON Schema for each card and handoff) | Nothing | 200 |
| Agents | `POST /agents/api/review` | Key for AI, rules without | 200 |
| Agents | `POST /agents/api/image-check` (satellite scenes, research only) | Key | 400 without a key |
| Agents | `POST /agents/api/decision` | A review from this session | 200 |
| Agents | `POST /agents/api/live-test` and `review-focus` | Key | 400 without a key |
| Agents | `POST` and `DELETE /agents/api/key` | Key to check | 200 |
| A2A | `GET /agents/{agent}/.well-known/agent-card.json` | Nothing | 200 |
| A2A | `POST /agents/{agent}/message:send` | `A2A-Version: 1.0`, key for AI agents | 200, or 503 without a key |
| Hydro RAG | `GET /agents/api/hydro/status` | Nothing | 200 |
| Hydro RAG | `POST /agents/api/hydro/search` | Nothing | 200 |
| Hydro RAG | `POST /agents/api/hydro/chat` | Key for AI, scenario text without | 200 |
| Satellite | `POST /agents/api/satellite` (`provenance` names the image source) | Nothing | 200 |
| Alerts | `GET /agents/api/alerts` | Nothing | 200 |
| Webhook | `POST /agents/api/hooks/huggingface` | `X-Webhook-Secret` | 503, off until `HF_WEBHOOK_SECRET` is set |

The agents are `evidence`, `vision`, `satellite`, `triage`, `challenger` and `review`.

### Health and readiness

`/health` says only that the program answers, with its version and commit. It checks nothing else, so use it to decide whether to restart a service. `/ready` checks each part and returns 503 if a required one is down. Use it to decide whether to send visitors to the site.

| Part in `/ready` | Required | What is checked |
| --- | --- | --- |
| `dashboard` | Yes, on `/ready` only | The page and the local records open |
| `agents` | Yes | The agent service answers |
| `contracts` | Yes | Every typed message produces its schema |
| `hydro_search` | Yes | The Qdrant index is loaded, with its passage count |
| `flood_model` | Yes | The research model is loaded and its fingerprint matches |
| `record_store` | Yes | SQLite or Postgres answers, with its row count |
| `model_service` | No | The camera model service answers. Cases still run without it |

Neither address calls an AI provider or returns a key, file path or server address. The models are in `src/hydroshield/health.py`.

### Typed messages

Every agent card and handoff is a strict Pydantic model in `backend/agents/contracts.py`. The sender checks it, and the receiver checks it again. Exact types are required, choices are enums and an unknown field is refused. No handoff can clear a hold: each step of a review records the hold, and a review where a later step drops it is rejected.

| Schema name | From | To |
| --- | --- | --- |
| `agent-card`, `agent-request` | Agents, A2A clients | A2A clients, agents |
| `evidence`, `vision`, `satellite-scene` | Evidence, Vision, Satellite | Triage, or a person for the maps |
| `triage`, `triage-reply`, `challenge`, `challenge-reply` | Triage, Challenger | The next agent, or an A2A client |
| `review-request`, `decision-request` | A person | Review coordinator |
| `review`, `receipt` | Review coordinator | A person, the dashboard and the receipt ledger |
| `alert-feed`, `action-card`, `card-feed` | Alerts, Challenger | A person |
| `card-seen` | A person | The notification bell |
| `handoff`, `store-check` | Review coordinator, record log | The named role, a person |
| `case-plan`, `run-trace` | Review coordinator | The other agents, a person |
| `run-settings` | Review coordinator | LangGraph config |
| `tool-read`, `tool-search-scenarios` | Triage or challenger | Read tools |
| `tool-propose-action` | Triage | Review coordinator |
| `tool-raise-concern` | Challenger | Review coordinator |
| `agent-note` | Challenger | Memory |
| `human-choice`, `run-label` | A person | Review coordinator, run history |
| `hydro-question`, `hydro-answer` | A person, Hydro | Hydro, a person |

Two incoming messages ignore unknown fields on purpose: the model service's status report and Hugging Face webhooks. Other software writes them and can add fields at any time, so refusing extras would report a working service as down or drop a real alert. Only the named fields are read, and those are checked strictly.

### Roles and tenants

The server checks the role on every action and answers 403 when the role may not do it. Receipts record the role as `reviewer_role`.

| Action | Everyone | Energy and control | Operator | Analyst | Supervisor |
| --- | --- | --- | --- | --- | --- |
| View | Yes | Yes | Yes | Yes | Yes |
| Use MCP tools | No | Yes | Yes | Yes | Yes |
| Label runs | No | No | Yes | Yes | Yes |
| Acknowledge | No | No | Yes | No | No |
| Refer, approve, reject | No | No | No | No | Yes |
| Export records | No | No | No | No | Yes |
| Release a hold | No | No | No | No | No |

An approval never releases a hold. Only new evidence does. Every result is a risk signal, and a person or a laboratory must confirm it.

The Railway model service has its own bearer-token roles in `backend/app/auth.py`. This table covers the dashboard and the agents only.

A visitor picks their own role, which is kept in an `httpOnly` cookie. This is not security until HydroShield has user accounts. The table is in `src/hydroshield/roles.py`.

Each record belongs to one tenant, set on the server with `HYDROSHIELD_TENANT` (default `demo`). A browser can't choose it. Every read of records, cards, runs and search passages filters by it.

A failed AI step in a run has `failure`, with a `category` such as `QUOTA`, `OVERLOADED`, `INVALID_KEY` or `TIMEOUT`, and the provider's status number. It never holds the key, the prompt or the provider's text.

## Model service on Railway

Base address: `https://hydroshield-production.up.railway.app`. It runs the FastAPI edge API only. No token is set, so reads are open and writes are refused.

| Building block | Method and path | Needs | Live status |
| --- | --- | --- | --- |
| Health | `GET /health` and `GET /ready` | Nothing | 200 |
| System | `GET /v1/system/status` | Token, once set | 200 |
| Camera model | `GET /v1/vision/readiness` | Nothing | 200 |
| Camera model | `GET /v1/vision/metrics` and `target-metrics` | Token, once set | 404, no scores |
| Camera model | `POST /v1/vision/analyze` | Token, once set | 422 for an empty request |
| Policy RAG | `POST /v1/evidence/search` and `brief` | Token, once set | 403, the synthetic station is not in the release |
| Policy RAG | `POST /v1/evidence/sops` and `incidents` | Token | Closed until a token is set (from the code) |
| Cases | `POST /v1/cases/evaluate` | Token, once set | 422 for an empty request |
| Pilot metrics | `POST /v1/metrics/pilot/evaluate` | Token, once set | 422 for an empty request |
| Reviews | `POST /v1/reviews`, `/{review_id}/approve` and `/{review_id}/commit` | Token | Not called, because they write |
| Reviews | `GET /v1/reviews/{review_id}` | Token, once set | 404 for an unknown review |
| Research | `GET /v1/research/runs` | Token, once set | 200, empty |
| Research | `GET /v1/research/satellite-context` | Token, once set | 503, not set up |
| A2A | `GET /.well-known/agent-card.json` | Same machine only | 404 from outside |

The Railway search index is empty. The Hydro chat uses its own index on Vercel, with the [water scenarios](SCENARIOS.md).

## MCP server, on your computer only

`bash scripts/run_mcp.sh` serves an AI app over stdio. Add `--http` for `http://127.0.0.1:8791/mcp`. It has nine tools and none can approve, reject or clear a hold. It is not on the public site. See [setup and tools](MCP_AGENTS.md).

## How the Railway paths line up

Railway's API description matches the one built from the `dev/kazuo` branch. Branch `d` now includes that branch. The local dashboard mounts the same API under `/edge`.

| Building block | Railway path | Our path | What the Vercel demo calls |
| --- | --- | --- | --- |
| Service health | `/health`, `/ready` | `/edge/health`, `/edge/ready` | Railway, through `vercel.json` |
| Camera model status | `/v1/vision/readiness` | `/edge/v1/vision/readiness` | Railway, through `vercel.json` |
| Camera model scores | `/v1/vision/metrics`, `/v1/vision/target-metrics` | Same, under `/edge` | Railway, through `vercel.json` |
| Vision agent | `/v1/vision/readiness` | `/edge/a2a/v1/message:send` | Railway, through `HYDROSHIELD_VISION_STATUS_URL` |
| Policy RAG | `/v1/evidence/search`, `/v1/evidence/brief` | `/agents/api/hydro/search`, `/agents/api/hydro/chat` | Hydro on Vercel. The Railway index is empty |
| Intake cases | `/v1/cases/evaluate` | `/demo/intake/...` | The dashboard on Vercel |
| Review agents, satellite, alerts and webhook | None | `/agents/...` | The agents on Vercel |

Railway's `/v1/evidence/brief` can write text only with a local Ollama model, which is off there. `/demo/rag/agent-brief` is a research runner for your own computer. On branch `d` it has no OpenRouter option, so it cannot spend a server key, and the public demo does not include it.
