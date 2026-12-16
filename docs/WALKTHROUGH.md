# Product walkthrough

This takes about ten minutes. Start the local demo with `bash scripts/run_demo.sh`, then open http://127.0.0.1:8765/. The public version is https://hydroshield-demo.vercel.app.

To check every step automatically, run `.venv/bin/python scripts/walkthrough_test.py`. It uses its own copy with empty records, so your demo is not touched. Add `--key` to test the AI steps with your own key at a hidden prompt.

## 1. Choose your role

Select your role at the top right. You start as **Everyone**, who can only look.

| Role | What it adds |
| --- | --- |
| Everyone | Looks around and asks Hydro |
| Energy and control | Sees sensor-feed cards and plant alarms, read-only. Can use MCP tools. Controls nothing |
| Operator | Acknowledges intake cases. Labels runs. Can use MCP tools |
| Water-quality analyst | Labels runs. Can use MCP tools |
| Supervisor | Refers, approves and rejects. Labels runs, exports records and can use MCP tools |

The bell, the buttons and Hydro's questions follow your role. No role can release a hold. You pick the role yourself, so it is not security until HydroShield has user accounts. The full table is under **Technical settings**.

## 2. See what needs attention

Open **Overview**. The two figures at the top are what a pilot would measure: the time from the first warning to an operator's acknowledgement, and false reviews per station-day. They are synthetic. Below them are two intake cases. The **bell** at the top right counts what is waiting for a person. Open it to see one card for each item. **Open case** takes you to the review. **Mark as seen** closes the card for your role and never changes the case or its hold.

## 3. Handle a water alert

1. Select **Review and acknowledge**. You can also open **Intake rehearsal** under **Human controls**.
2. Choose **Operator** at the top right. Under INTAKE-01, enter a name, tick **I reviewed this evidence** and select **Acknowledge intake case**. It records 09:17 UTC.
3. Choose **Supervisor** at the top right, tick the approval box and select **Approve simulated handoff**. The case goes to the water-quality analyst.
4. Under INTAKE-02, approve the handoff the same way. The sensor fault goes to the OT lead. The case stays on hold.

## 4. Run the agents and the satellite model

1. Open **Technical settings**, then **Agentic actions**.
2. Under **Review one case**, choose INTAKE-01 or INTAKE-02 and select **Run agents**.
3. Choose SAT-02. Compare the trained model's water map with the water index and the expert label. The line above the maps names the image source: a saved copy, or [Google Earth Engine](ML_DEPLOYMENT.md#satellite-images-from-google-earth-engine) once you turn it on.
4. As the **Supervisor**, under **Cases and handoffs**, enter a name and select **Approve** or **Reject**.
5. Still as the Supervisor, under **Records**, download the receipts or handoffs, or select **Check the log** to see whether any earlier record was changed.
6. Under **Run history**, open a run to see its plan, steps, sources and AI tokens. If an AI step failed, it shows why, such as a used-up quota. **Open for a decision** brings back a run that still waits for a person, also after a restart.

## 5. Turn on the AI

Paste your OpenRouter or Gemini key in the Hydro chat and select **Check and use**, or use **Technical settings**. The agents and the Hydro chat then use it. Without a key, the agents follow fixed rules and Hydro shows the matching scenario.

## 6. Ask Hydro

Select the **Hydro** bubble at the bottom right. Ask "Why is INTAKE-02 on hold?" or "What is the turbidity policy?". Hydro answers only from the [water scenarios](SCENARIOS.md) and shows which one it used.

## 7. Finish on the results

Open **Indicators**, then **Pilot results**. These numbers are synthetic and are not results from a real utility.

## 8. Connect another AI app

On your computer, an app such as Claude Desktop can read cases and run a review through [MCP](MCP_AGENTS.md). It can't approve anything. The decision still waits for you on the dashboard.

## 9. Check the agents

1. As an operator, analyst or supervisor, under **Run history**, mark a run as good or bad. Pick a reason for a bad one. The page groups the bad runs by reason, so you can see what to fix first.
2. Run `PYTHONPATH=src:. .venv/bin/python scripts/run_agent_evals.py` to test 20 cases without AI. Add `--live` to use your own key and an AI judge.

## How a case is decided

Under **Agentic actions**, select **Run all four cases**. Open a case under **How a case is decided** to see each step.

| Block | What it reads | Model or rule | What it can do |
| --- | --- | --- | --- |
| Evidence agent | Readings, sensor health and lab result | Fixed intake rule | Qualify the case or hold it |
| Vision agent | Camera model status, from Railway on the public site | No image is read for these cases | Report the status only |
| Satellite agent (SAT cases) | One public satellite image | SegFormer + LoRA and a water index, research only | Show two water maps. The case stays on hold |
| Triage agent | The checked facts | Your OpenRouter or Gemini model, or fixed rules without a key | Pick one permitted step. Ask once for a scenario or past runs, or ask for a second check |
| Challenger agent | The same facts and the suggested step | The same provider. Skipped without a key, and for a simple case | Add a hold. It can never remove one |
| Citation check | Every claim and the source it names | Fixed check | Drop a claim that its source doesn't support |
| Hydro chat | The demo scenarios | Scenario search, plus your AI model with a key | Explain a case or policy. It does not feed the decision |
| Person | The suggested step, the facts and any hold | Human judgement | Approve or reject, which writes the receipt |

Triage and challenger normally use the same model, so the second check is not independent. The satellite model and the camera model are separate. Neither can release a hold.

### Which model does what

| Model | Job | State |
| --- | --- | --- |
| SegFormer-B0 with LoRA | Water map for the two satellite scenes | Research only. The simple water index scored better |
| SegFormer-B0 | Reference for the camera water mask, named in the [risk design](../configs/staged_water_risk.yaml) | No approved camera model |
| YOLO11n-seg | A newer [candidate](ADR-021-YOLO11N-SEG-WATER-SEGMENTATION.md) for the same camera mask. The camera service can load either type | Candidate, not approved |
| SmolLM2-135M with LoRA | Words public observations for the [research study](PUBLIC_INDICATOR_PIPELINE.md) | Offline only. The agents and Hydro don't use it |
| Your OpenRouter or Gemini model | Triage, challenger and Hydro | Used only with your key |

The local demo's camera service runs a small generated test model, not a trained one.

### The agents choose the path, within limits

The path depends on the case. With a key, these two cases go different ways:

| | INTAKE-01 | INTAKE-02 |
| --- | --- | --- |
| What the facts show | Both readings are valid and above the limit | One reading is missing and the sensor is stale |
| Effort | One AI call | Two AI calls, because the case is on hold |
| Path | Plan, evidence and camera status, triage, citation check, person | The same, with the challenger after triage |
| If triage is unsure | It can ask for a second check, a scenario or past runs | It can ask for a scenario or past runs |
| Suggested step | Refer to the water-quality analyst | Check the sensor feed. The hold stays |

Without a key, both use the fixed rules and no AI. A satellite case runs the satellite agent instead of the evidence and camera agents. It never gets the scenarios, because they say how the model scored against the expert label.

The code sets the limits, not the AI. It offers only permitted steps, allows one extra lookup and stops AI calls at 8,000 tokens for each run. All numbers come from code. An agent can quote a number from a fact, and the citation check drops a claim with any other number.

## Where each feature lives

Each feature has one place on the dashboard.

| Building block | Page | Address | Code |
| --- | --- | --- | --- |
| Intake cases and rule | Overview, Intake rehearsal | `/demo/intake/state` | `backend/intake_rehearsal.py` |
| Service notices | Overview | `GET /agents/api/alerts` | `backend/agents/alerts.py` |
| Cards that need a person | Bell, with the same list on Agentic actions | `/agents/api/cards` | `backend/agents/cards.py` |
| Review one case | Agentic actions | `POST /agents/api/review` | `backend/agents/crew.py` |
| Satellite maps | Agentic actions, with a SAT case | `POST /agents/api/satellite` | `backend/agents/satellite.py`, `earth_engine.py` |
| Review flow, plan and saved steps | Run history | `/agents/api/runs` | `backend/agents/flow.py`, `checkpoints.py` |
| Agent memory | Run history, under Memory used | None | `backend/agents/memory.py` |
| Citation check | Run history, under Claims | None | `backend/agents/citations.py` |
| Labels and test cases | Run history | `/agents/api/runs/{trace_id}/label` | `backend/agents/runs.py`, `backend/evals/` |
| Other AI apps (MCP) | None, local only | stdio or `127.0.0.1:8791/mcp` | `backend/agents_mcp.py` |
| Research from arXiv | None, through MCP only | None | `backend/research_arxiv.py` |
| Decision and receipt | Agentic actions | `POST /agents/api/decision` | `backend/agents/records.py` |
| Record log, downloads and check | Agentic actions | `/agents/api/exports/...` | `backend/agents/store.py` |
| Typed messages | Agentic actions | `/agents/api/contracts` | `backend/agents/contracts.py` |
| AI key and connection test | API key and runtime | `/agents/api/key`, `/agents/api/live-test` | `backend/agents/providers.py` |
| Questions about scenarios and policies | Hydro bubble | `/agents/api/hydro/chat` | `backend/agents/hydro_chat.py`, `knowledge.py` |
| Camera model | Flood review | `/edge/v1/vision/...` | `backend/app/` |
| Health and readiness | API playground | `/health`, `/ready` | `src/hydroshield/health.py` |

## The review as a LangGraph flow

```mermaid
flowchart LR
  accTitle: How a review moves between agents
  accDescr: The plan sends the case to evidence and camera status in parallel, or to the satellite agent. The brief joins them. Triage may ask for one lookup or a second check by the challenger. The citation check and review follow, then the run stops until a person decides.
  plan --> evidence & vision & scenarios --> brief
  plan --> satellite --> brief
  brief --> triage
  brief -->|rules only| review
  triage <-->|once| lookup
  triage -->|on hold, or asks| challenger --> citations
  triage --> citations --> review --> person
```

The review is a [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) graph with a typed Pydantic state. Each handoff is a `Command` that names the next step and carries a checked update. Each step sees only its own inputs: the challenger gets the suggested step but not triage's reasons. A step can write only the fields on its list. A hold can be added but never removed, not even by the person's step.

The steps are saved as the run goes, so a stopped run continues from the last finished step. The run pauses at the person with LangGraph's `interrupt`. LangSmith tracing is turned off in code, so no case data goes there.

## What we took from the articles

### Anthropic: multi-agent research system

[The article](https://www.anthropic.com/research/multi-agent-research-system) describes agents that research open questions.

| Idea | In HydroShield |
| --- | --- |
| A lead agent saves its plan | The coordinator saves a typed plan before any other step. It is a fixed rule, not an AI |
| Agents work in parallel | Evidence, camera status and scenarios are read together, each with a time limit |
| Match effort to the task | Rules only, one AI call, or two. Each run has a token limit |
| A separate citation step | A fixed check drops claims that their source doesn't support |
| Clear jobs for each agent | Each agent card lists its purpose, inputs, outputs and limits |
| Start testing with about 20 cases | 20 cases: 18 synthetic and 2 public satellite scenes |
| One AI judge with a score and a pass or fail | Done, next to fixed checks. They judge the result, not the route |
| Resume after a failure | Done, from the saved steps |
| Trace decisions without reading private content | The trace holds steps, sources and tokens. It has no prompts or keys |

Not used:

- **Many AI agents at once.** The article says they use about 15 times more tokens than a chat and suit work that splits into independent parts. A water case is small and each step needs the one before.
- **Agents that create other agents, or rewrite their own prompts.** The steps must stay the same for an audit.

### DeepLearning.AI and Letta: agent memory

We could read only the [course page](https://www.deeplearning.ai/courses/llms-as-operating-systems-agent-memory), not the lessons. HydroShield has three memory tiers, each with a size limit:

| Tier | What it holds | Limit (characters) |
| --- | --- | --- |
| Core | The case facts and permitted steps, always in the prompt | 6,000 |
| Recall | Earlier runs of the same case, only when triage asks | 800 |
| Archive | Demo scenarios, only when triage asks | 2,400 |

Agents can't edit holds, decisions or receipts. The trace shows how much of each tier was used. Not used: agents that rewrite their own core memory, because an agent could then change the facts it is judged on.

### Hamel Husain: evals

[The article](https://hamel.dev/blog/posts/evals/) describes three levels.

| Level | In HydroShield |
| --- | --- |
| 1. Fast checks on every change | 20 cases and fixed checks, part of the normal test suite |
| 2. Human labels and an AI judge | Good or bad labels with a reason, bad runs grouped by reason. `--align` compares the judge with your labels and reports agreement, precision and recall |
| 3. Tests with real users | Not built. It needs a real pilot |

Don't rely on the judge until you have labelled at least 25 runs and it agrees with you.

## Why this is a product and not a wrapper around an AI model

A wrapper sends text to a model and shows the answer. HydroShield still works when the model is switched off.

- **Its own cases and policies.** The agents and Hydro use the [water scenarios](SCENARIOS.md), and not general knowledge from the web. They are demo data so far, not approved utility procedures.
- **A typed workflow.** Every message between steps has a strict schema, and code decides which steps are permitted.
- **Holds and a person.** No AI can clear a hold or approve a step.
- **Receipts.** Each decision is linked to the records before it, so a later change shows up.
- **Evals and feedback.** Test cases run with every change. Labels show which mistakes to fix first.

What is still missing: data from a real utility, approved procedures, results from a field pilot, and a satellite model that beats the water index.
