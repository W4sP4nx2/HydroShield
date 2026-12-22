# Product walkthrough

This takes about ten minutes. Start the local demo with `bash scripts/run_demo.sh`, then open http://127.0.0.1:8765/. The public version is https://hydroshield-demo.vercel.app.

To check every step automatically, run `.venv/bin/python scripts/walkthrough_test.py`. It uses its own copy with empty records, so your demo is not touched. Add `--key` to test the AI steps with your own key at a hidden prompt.

## 1. Sign in with a demo account

Select **Sign in** at the top right and choose a demo account. There is one for each role, and none has a password. Signed out, you are **Everyone** and can only look.

| Role | What it sees first | What it can do |
| --- | --- | --- |
| Everyone | No tasks. The open cases are listed for information | Look, run a review and ask Hydro |
| Energy and control | Sensor-feed cards, read-only | The same, plus the event log and MCP tools. Controls nothing |
| Operator | The intake case to acknowledge | Acknowledge a case, label runs, use MCP tools |
| Water-quality analyst | Flood, water and satellite holds, concerns and checks to review | Label runs, use MCP tools |
| Supervisor | Cards that need a decision | Refer, approve, reject, label runs, export records, read the event log, use MCP tools |

Every role can start a review, and INTAKE-02 stays on hold for all of them. The agents get the history tool for every role except Everyone.

The bell, the buttons and Hydro's questions follow your role. No role can release a hold. To act as another role, sign in with its account. Your access lasts ten minutes and renews by itself while the page is open. Anyone can use these accounts, so they don't prove who you are. [ADR-023](ADR-023-SIGN-IN-TOKENS-AND-SESSIONS.md) explains how sign-in works. The full table is under **Technical settings**.

### Your account

Once you are signed in, the button at the top right says **Welcome** with your role and initials. It opens a small menu: **Dashboard**, **Profile**, **Account settings**, **Switch demo account** and **Sign out**. On the Account settings page you can set a display name, your language and whether the bell shows a number. The bell always lists every case that needs a person.

The demo asks for no personal data. There is no field for an email address, password, birth year or gender, and no linked accounts. The settings belong to your browser, so other people who use the same demo account don't see them. They are kept for 8 hours after the last change. On your own computer, a restart removes them too.

### Choose your language

The menu beside the bell switches between English, Brazilian Portuguese and Thai. Only the page's text changes. Cases, holds, records and decisions stay the same. You can also ask Hydro in any of the three languages. Research pages, scenarios and policies stay in English. The Portuguese and Thai texts were drafted by machine and need review by a native speaker.

## 2. See what needs attention

Open **Overview**. Six small cards show the cases on hold, the decisions that wait for a person, the agent engine, how far the real AI test got, and the two figures that a pilot would measure. Those two are from a simulated pilot. Select **Details** on a card to read more. Below the cards are two intake cases. **What the agent team adds to an LLM** lists six things, such as memory and tools, with their status and the code or test behind each. **How a case is checked** explains the three steps and opens a tour of saved examples. The **bell** at the top right counts your role's open tasks. Each case has one card, in one of three groups. **Decide now** holds cases that wait for your decision, and a card leaves when you act on the case. **Review** holds cases to check, and **Mark as reviewed** closes the card for your role. **For information** is closed at first and is not counted. Nothing in the bell changes a case or its hold.

## 3. Handle a water alert

1. Select **Review and acknowledge**. You can also open **Intake rehearsal** under **Human controls**.
2. Sign in as the **Operator** at the top right. Under INTAKE-01, enter a name, tick **I reviewed this evidence** and select **Acknowledge intake case**. It records 09:17 UTC.
3. Sign in as the **Supervisor** at the top right, tick the approval box and select **Approve simulated handoff**. The case goes to the water-quality analyst.
4. Under INTAKE-02, approve the handoff the same way. The sensor fault goes to the OT lead. The case stays on hold.

## 4. Run the agents and the satellite model

1. Open **Technical settings**, then **Agentic actions**.
2. Under **Review one case**, choose one of the six cases and select **Run agents**.

   | Case | What it shows | Hold |
   | --- | --- | --- |
   | INTAKE-01 | Two valid turbidity readings above the limit | No |
   | INTAKE-02 | A missing reading and a stale sensor | Yes |
   | FLOOD-01 | A river level above the demo band. A signal, not a confirmed flood | Yes |
   | WATER-01 | Low chlorine, and more complaints than usual. No laboratory result | Yes |
   | SAT-01, SAT-02 | Satellite water maps from a research model | Yes |

3. Choose SAT-02. Compare the trained model's water map with the water index and the expert label. The line above the maps names the image source: a saved copy, or [Google Earth Engine](ML_DEPLOYMENT.md#satellite-images-from-google-earth-engine) once you turn it on.
4. Under **Human decision**, enter an alias. The **Operator** can select **Acknowledge** or **Flag a gap**. The **Supervisor** can select **Forward** or **Flag a gap**.
5. Still as the Supervisor, under **Records**, download the receipts or handoffs, or select **Check the log** to see whether any earlier record was changed.
6. Read **Handover checks**. Each case has one closed row with its most pressing check and a count for each check. Open a row for the details. The monitor lists what a person should look at: a case that has waited for more than 30 minutes, a decision that differs from the agents' step, a likely false alarm, or a missing record. A late case or a missing record goes to the supervisor's bell, and the other checks go to the analyst's. The monitor can't decide or release anything.
7. Under **Run history**, open a run to see its plan, steps, sources and AI tokens. If an AI step failed, it shows why, such as a used-up quota. **Open for a decision** brings back a run that still waits for a person, also after a restart.

## 5. Turn on the AI

Paste your OpenRouter, Gemini or Groq key in the Hydro chat and select **Check and use**, or use **Technical settings**. The agents and the Hydro chat then use it. Without a key, the agents follow fixed rules and Hydro shows the matching scenario.

## 6. Ask Hydro

The site opens on **Get started**, with the Hydro chat in the page. On every other page, select the **Hydro** bubble at the bottom right. It is the same conversation. Ask "Why is INTAKE-02 on hold?" or "What is the turbidity policy?". Hydro answers questions about cases and policies only from the [water scenarios](SCENARIOS.md), and shows which one it used.

Ask "What is water governance?" to see a background answer. It comes from our short summaries of two UN reports, [2003](sources/WWDR_2003.md) and [2006](sources/WWDR_2006.md), or of [UNU-INWEH's six areas](sources/UNU_INWEH_WATER_MANAGEMENT.md). Each one is labelled as background and not a site regulation. A question that names a case, a reading or a site never gets background, and background never changes a case or a hold.

**Choose a model** in the chat box switches the AI for the next answer. The list is fixed in `backend/agents/models.py`, and each model needs a key from the company beside its name. The small ring shows how much of the model's context window the last answer used. **+** starts a new chat.

With a key, a small team answers. A planner reads the question and the last turns, and gives searches to up to three specialists. A writer answers from what they found, and a critic checks the answer. Open **Agents that worked on this** under an answer to see who did what.

| Ask about | Where the specialist looks |
| --- | --- |
| Policies, cases, roles or background | The local files |
| "What did we decide earlier on INTAKE-02?" | Your own record log. Sign in with a role that may read records |
| "What is the latest USGS turbidity?" | USGS at Hackberry Bay and Open-Meteo near Blumenau. Nothing you typed is sent |
| "Find papers on turbidity" | arXiv, only when the server has `HYDROSHIELD_OUTSIDE_SEARCH=1` |

## 7. Finish on the results

Every page under **Indicators** starts with the same three steps: **1 · Reading**, **2 · Rule** and **3 · Human decision**. A chip says whether the data is real, synthetic or simulated. Below that is one chart or table. Everything else is in closed sections.

- **Flood review** and **Water** show the cases FLOOD-01 and WATER-01. Select **Start a review**, then acknowledge, forward or flag a gap as on the case page. The time is recorded.
- **Cybersecurity** has the same three choices for OT-01. They stay in this browser tab.
- **Turbidity replay**, **Review timing**, **One daily review**, **Satellite** and **Pilot results** have no buttons, because nothing is decided there.

Open **Indicators**, then **Pilot results**. These numbers are synthetic and are not results from a real utility.

## 8. Connect another AI app

To try the built-in MCP client first, open [Plugins](http://localhost:8765/#plugins) while signed in. Select **Connect** on **Earthdata**, then **Test**. Look for a count of GPM IMERG rainfall collections. Repeat with **Open-Meteo Flood** for a one-day river forecast at Blumenau and **Water Quality Portal** for a count of US turbidity results. Those two need our own MCP server: run `bash scripts/run_mcp.sh --http` in a second terminal. Reload to see the results again. Choose **Disconnect** on each card to clear them. These [public examples](MCP_AGENTS.md#connect-a-plugin) leave case evidence and holds unchanged.

Choose **Use in another app** to copy the configuration for an external client.

On your computer, an app such as Claude Desktop can read cases and run a review through [MCP](MCP_AGENTS.md). It can't approve anything. The decision still waits for you on the dashboard.

## 9. Check the agents

1. As an operator, analyst or supervisor, under **Run history**, mark a run as good or bad. Pick a reason for a bad one. The page groups the bad runs by reason, so you can see what to fix first.
2. Run `PYTHONPATH=src:. .venv/bin/python scripts/run_agent_evals.py` to test 24 cases without AI. Add `--live` to use your own key and an AI judge.
3. Open **System overview**. On the public site, a tile also shows how full the shared record store is. The first line says whether all parts are running. The tiles count runs, AI calls, failures by reason, open holds and waiting cards. As a supervisor, or in energy and control, you also see recent events. Select a run's number to open it in **Run history**.

4. On [localhost](http://localhost:8765/#system), find **Replay performance**. Check the engine version and the time of the last evaluation. Compare the Python and Rust medians, then expand **Evaluation checklist** for the targets and p95 times. All three rows should show **Exact match** before you use the speedups. If you see **Python fallback**, follow the [local replay checks](REPLAY_PERFORMANCE.md) and select **Refresh**. Refresh reads the report without running the benchmark.

## 10. Check that tenants stay apart

A tenant is one organisation. The demo uses `demo`. Set `HYDROSHIELD_TENANT` to another name and start again, on the same database. The new tenant sees no runs, decisions or receipts from the first one, and can't open them by ID. The automatic walkthrough does this for you with a second copy.

## Where HydroShield fits in water management

UNU-INWEH, the UN University's institute for water, groups water management into [six areas](sources/UNU_INWEH_WATER_MANAGEMENT.md). We use them only to show where HydroShield fits. UNU-INWEH has not reviewed it.

| Area | HydroShield |
| --- | --- |
| Support in decision-making | Its main job. Agents suggest a step, and a person decides |
| Governance | Roles, hold rules, receipts and the record log |
| Provision of services | The work of operators and analysts on an alert |
| Direct intervention | None. It controls no pump, valve or setpoint |
| Social impact | No claim. There is no evidence for one |
| Centralization and decentralization | No position. Each organisation is its own tenant |

## Where records are kept

| | On your computer | On the public site |
| --- | --- | --- |
| Store | A SQLite file | Redis in Singapore, over an encrypted connection |
| How long | Until you delete it | 6 hours at most. A Redis restart can lose them sooner |
| Who sees a record | Anyone who uses the local demo | Only the browser that made it |
| Downloads | On | Off, because receipts hold typed names |

The public site uses a free Redis plan, so the service sets its own limits:

| Limit | Value | What happens |
| --- | --- | --- |
| All records of the tenant | 20 MB of the plan's 30 MB, or 2,000 visitors | The visitors seen longest ago are removed first |
| One visitor | 512 KB packed | The page asks for a new private window. A review needs about 10 KB |
| Changes by one visitor | 40 a minute | The page asks to wait a minute |
| Redis commands | 45 a second for each running copy, after a short burst | Requests wait their turn |
| AI requests | 30 an hour for each visitor, 600 for the whole site | The page says when the limit is reached |
| Decisions | 20 a minute for each visitor, 200 for the whole site | The page asks to wait a minute |
| Connections | 3 for records and 2 for sign-in, for each running copy, of 30 in all | Requests wait their turn |
| Redis full or down | | The running copy keeps the records itself, and `/ready` says so |

A visitor is one browser session. Someone who clears their cookies gets a new share, so the limit for the whole site is the firm one.

Old working data goes away by itself. Redis removes its copies after 6 hours. On your computer, the saved steps of a run go after a week, and files left by a stopped service go after a day. Records of decisions stay, unless you set `HYDROSHIELD_KEEP_RECORD_DAYS` to 30 or more. At the next start, a log with older records moves to `tmp/agents/archive/` and a new one begins. An archive is deleted once its newest record is that old too.

Vercel decides how many copies run. With many copies at once, the total can still pass the plan's 100 commands a second.

## How a case is decided

Under **Agentic actions**, select **Run all cases**. Open a case under **How a case is decided** to see each step.

| Block | What it reads | Model or rule | What it can do |
| --- | --- | --- | --- |
| Evidence agent | Readings, sensor health and lab result | Fixed intake rule | Qualify the case or hold it |
| Vision agent | Camera model status, from Railway on the public site | No image is read for these cases | Report the status only |
| Satellite agent (SAT cases) | One public satellite image | SegFormer + LoRA and a water index, research only | Show two water maps. The case stays on hold |
| Triage agent | What its [tools](#which-case-uses-which-tools) return | Your OpenRouter, Gemini or Groq model, or fixed rules without a key | Propose one permitted step, or ask for a second check |
| Challenger agent | What its own tools return, and the suggested step | The same provider. Skipped without a key, and for a simple case | Add a hold. It can never remove one |
| Citation check | Every claim and the source it names | Fixed check | Drop a claim that its source doesn't support |
| Handover monitor | Every run, handoff, decision and receipt of one visitor | Fixed rules | Tell people with a note and a card. It can't change anything |
| Hydro chat | The demo scenarios, and labelled background for questions about governance | Scenario search, plus your AI model with a key | Explain a case or policy. It does not feed the decision |
| Person | The suggested step, the facts and any hold | Human judgement | Forward or flag a gap, which writes the receipt |

Triage and challenger normally use the same model, so the second check is not independent. The satellite model and the camera model are separate. Neither can release a hold.

### Which model does what

| Model | Job | State |
| --- | --- | --- |
| SegFormer-B0 with LoRA | Water map for the two satellite scenes | Research only. The simple water index scored better |
| SegFormer-B0 | Reference for the camera water mask, named in the [risk design](../configs/staged_water_risk.yaml) | No approved camera model |
| YOLO11n-seg | A newer [candidate](ADR-021-YOLO11N-SEG-WATER-SEGMENTATION.md) for the same camera mask. The camera service can load either type | Candidate, not approved |
| SmolLM2-135M with LoRA | Words public observations for the [research study](PUBLIC_INDICATOR_PIPELINE.md) | Offline only. The agents and Hydro don't use it |
| Your OpenRouter, Gemini or Groq model | Research team, triage, challenger and the Hydro team | Used only with your key |

The local demo's camera service runs a small generated test model, not a trained one.

### The agents choose the path, within limits

The path depends on the case. With a key, these two cases go different ways:

| | INTAKE-01 | INTAKE-02 |
| --- | --- | --- |
| What the facts show | Both readings are valid and above the limit | One reading is missing and the sensor is stale |
| Effort | Research team and one deciding agent | Research team and two deciding agents, because the case is on hold |
| Path | Plan, evidence and camera status, research team, triage, citation check, person | The same, with the challenger after triage |
| If triage is unsure | It can ask for a second check | The second check always runs |
| Suggested step | Refer to the water-quality analyst | Check the sensor feed. The hold stays |

Without a key, both use the fixed rules and no AI. A satellite case runs the satellite agent instead of the evidence and camera agents.

The code sets the limits, not the AI. It offers only permitted steps, and stops AI calls at 12,000 tokens or 30 seconds for each run. All numbers come from code. An agent can quote a number from a fact, and the citation check drops a claim with any other number.

### The coordinator and its workers

The review coordinator is a fixed program, not an AI. It writes the plan, starts each worker, checks what comes back, and stops at a person. Each worker does one job and knows only its own inputs.

```mermaid
flowchart TB
  accTitle: The coordinator, its workers and the person
  accDescr: The review coordinator plans the review. It gives work to the evidence, camera status, satellite, research team, triage, challenger, citation and guardrail steps, and each one reports back to it. The coordinator then waits for a person, who approves or rejects. The handover monitor reads the handoffs, decisions and receipts, and sends notes to the person. It has no path back to the coordinator.
  coordinator[Review coordinator<br/>fixed rules] <--> evidence[Evidence] & camera[Camera status] & satellite[Satellite]
  coordinator <--> research[Research team<br/>AI] & triage[Triage<br/>AI] & challenger[Challenger<br/>AI] & citations[Citation check] & guardrail[Guardrail]
  coordinator --> person[Person] --> records[(Handoffs, decisions, receipts)]
  records --> monitor[Handover monitor<br/>fixed rules] -.->|notes only| person
```

| Step in this walkthrough | Who works | What comes back | Who decides |
| --- | --- | --- | --- |
| 2. See what needs attention | Alerts, handover monitor | Cards under the bell | Nobody yet |
| 3. Handle a water alert | Evidence | A qualified case or a hold | Operator acknowledges, supervisor refers |
| 4. Run the agents | Coordinator, with every worker that the case needs | One suggested step, its facts and any hold | Supervisor approves or rejects |
| 4. Read Handover checks | Handover monitor | Notes about delays, disagreements, likely false alarms and missing records | Analyst or supervisor |
| 6. Ask Hydro | Hydro | An answer with its source | Nobody. Hydro never feeds a decision |

A person's decision always stands. When it differs from the agents' step, the monitor writes a note and asks for a label, and the [test cases](#9-check-the-agents) can use that label later.

## Where each feature lives

Each feature has one place on the dashboard. [Feature status](FEATURE_STATUS.md) says which ones use real, synthetic or research data.

| Building block | Page | Address | Code |
| --- | --- | --- | --- |
| Intake cases and rule | Overview, Intake rehearsal | `/demo/intake/state` | `backend/intake_rehearsal.py` |
| Service notices | Bell, under For information | `GET /agents/api/alerts` | `backend/agents/alerts.py` |
| Each role's tasks | Bell | `/agents/api/cards` | `backend/agents/cards.py` |
| Review one case | Agentic actions | `POST /agents/api/review` | `backend/agents/crew.py` |
| Satellite maps | Agentic actions, with a SAT case | `POST /agents/api/satellite` | `backend/agents/satellite.py`, `earth_engine.py` |
| Review flow, plan and saved steps | Run history | `/agents/api/runs` | `backend/agents/flow.py`, `checkpoints.py` |
| Research team | Run history, as the step before triage | None | `backend/agents/research.py` |
| Agent tools | Run history, beside each step | None | `backend/agents/tool_agents.py` |
| Agent memory | Run history, under Memory used | None | `backend/agents/memory.py` |
| Citation check | Run history, under Claims | None | `backend/agents/citations.py` |
| Guardrail | Agentic actions, as the step before the review | None | `backend/agents/guardrail.py` |
| Support desk team | Agentic actions | `/agents/api/roster`, `/agents/{name}/instructions` | `backend/agents/roster.py`, `instructions.py` |
| A2A format | Agentic actions, under Show A2A JSON | `/agents/api/runs/{run_id}/a2a`, `/agents/{agent}/message:send` | `backend/agents/a2a.py`, `a2a_format.py` |
| Labels and test cases | Run history | `/agents/api/runs/{trace_id}/label` | `backend/agents/runs.py`, `backend/evals/` |
| Other AI apps (MCP) | None, local only | stdio or `127.0.0.1:8791/mcp` | `backend/agents_mcp.py` |
| Research from arXiv | MCP. Hydro only with `HYDROSHIELD_OUTSIDE_SEARCH=1` | None | `backend/research_arxiv.py` |
| Demo sign-in | Button at the top right | `/demo/session`, `/demo/roles` | `src/hydroshield/sessions.py`, `backend/role_routes.py` |
| Account settings | Menu at the top right | `/demo/account` | `src/hydroshield/accounts.py`, `backend/account_routes.py` |
| Handover monitor | Agentic actions, and the bell | `GET /agents/api/handovers` | `backend/agents/monitor.py` |
| Request limits | None | Every AI and decision route | `backend/agents/limits.py` |
| Removal of old data | None | None | `backend/agents/cleanup.py` |
| Decision and receipt | Agentic actions | `POST /agents/api/decision` | `backend/agents/records.py` |
| Record log, downloads and check | Agentic actions | `/agents/api/exports/...` | `backend/agents/store.py` |
| Typed messages | Agentic actions | `/agents/api/contracts` | `backend/agents/contracts.py` |
| AI key and connection test | API key and runtime | `/agents/api/key`, `/agents/api/live-test` | `backend/agents/providers.py` |
| Questions about scenarios and policies | Hydro bubble | `/agents/api/hydro/chat` | `backend/agents/hydro_chat.py`, `answer_team.py`, `sources.py`, `knowledge.py` |
| Languages | Menu beside the bell | `/i18n/en.json`, `pt-BR.json`, `th.json` | `frontend/demo/language.js`, `backend/agents/portuguese.py`, `thai.py` |
| Shared records of the public site | System overview, hosted only | `/ready` | `backend/agents/shared.py` |
| Counts and event log | System overview | `/agents/api/overview`, `/agents/api/events`, `/demo/events` | `backend/agents/overview.py`, `src/hydroshield/events.py` |
| Local replay timings and output checks | System overview → Replay performance | `/demo/replay/performance` | `src/hydroshield/evaluation/replay_report.py` |
| Camera model | Flood review | `/edge/v1/vision/...` | `backend/app/` |
| Health and readiness | API playground | `/health`, `/ready` | `src/hydroshield/health.py` |

## The review as a LangGraph flow

```mermaid
flowchart LR
  accTitle: How a review moves between agents
  accDescr: The plan sends the case to evidence and camera status in parallel, or to the satellite agent. The brief joins them. The research team searches the scenarios, except for a satellite case. Triage and challenger each call read tools before they answer. The citation check, the guardrail and the review follow, then the run stops until a person decides.
  plan --> evidence & vision --> brief
  plan --> satellite --> brief
  brief --> research[research team] --> triage
  brief -->|satellite| triage
  brief -->|rules only| guardrail
  triage <--> tools[read tools] <--> challenger
  triage -->|on hold, or asks| challenger --> citations
  triage --> citations --> guardrail --> review --> person
```

The review is a [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) graph with a typed Pydantic state. Each handoff is a `Command` that names the next step and carries a checked update. Each step sees only its own inputs: the challenger gets the suggested step but not triage's reasons. A step can write only the fields on its list. A hold can be added but never removed, not even by the person's step.

The steps are saved as the run goes, so a stopped run continues from the last finished step. The run pauses at the person with LangGraph's `interrupt`. LangSmith tracing is turned off in code, so no case data goes there.

The guardrail is plain code. It repeats the limits before a person sees the case: no hold was lost, the step is permitted, cited facts belong to the case, every claim has a source, and the AI stayed within its token limit. It can add a hold and never clear one. Limits on a request, such as the role and the number of calls, stay where the request comes in.

The research team is a graph of its own. A planner gives a search to one or two specialists, for rules, cases, operations or background. Each one searches only its own part, keeps what helps, and may search once more with better words. Triage then reasons over those sections and has no search tool. If the team fails, triage goes on without them. [ADR-027](ADR-027-AGENT-SWARM.md) has the design.

Triage and challenger are agents made with [`create_agent`](https://docs.langchain.com/oss/python/langchain/agents), which replaced LangGraph's older `create_react_agent`. Each one calls tools in a loop and ends with its one final tool.

| Part of LangGraph | What HydroShield keeps there |
| --- | --- |
| Config | Tenant, role, provider, effort, token limit and trace ID. Never a key |
| Runtime context | The case, the tenant, the role and the memory that the tools read. Not saved |
| Cache | Scenario searches and satellite results, for 10 minutes, with a size limit |
| Checkpointer | The finished steps, in the record log's database |

### Which case uses which tools

The case type sets the tools. An agent can't name another case, tenant or role, because no tool has a field for it.

| Data in HydroShield-data | Case | Steps before triage | Read tools |
| --- | --- | --- | --- |
| Intake, river and treated-water readings, sensor health and lab results (synthetic) | INTAKE-01, INTAKE-02, FLOOD-01, WATER-01 | Evidence, camera status, research team | `get_case_facts`, `get_camera_status`, `get_recall_memory`. Only the challenger also has `search_scenarios` and `search_background` |
| Sen1Floods11 scenes (public) | SAT-01, SAT-02 | Satellite | `get_case_facts`, `get_satellite_result`, `get_recall_memory` |
| BATADAL replay of tank levels and pressures (public, simulated) | None | None | None. It has no water-quality readings, and its [main check](WATER_QUALITY_AND_LLM_MVP.md#scores-in-the-batadal-replay) found 0 of 5 attacks |

`search_background` finds the UN background pages. It returns no ID, so an agent can't cite one for a claim, a step or a hold. The run lists what was read as "Background read, not cited".

A satellite case never gets the scenarios, because they say how the model scored against the expert label.

```mermaid
flowchart LR
  accTitle: Tools for each kind of case
  accDescr: An intake case gives both agents the case facts, camera status, scenario sections and earlier decisions. A satellite case gives the case facts, satellite result and earlier decisions. Triage ends by proposing a permitted step. The challenger ends by raising a concern or none. Then a person decides.
  intake[Intake case] --> r1[facts, camera status,<br/>scenarios, earlier decisions]
  scene[Satellite scene] --> r2[facts, satellite result,<br/>earlier decisions]
  r1 & r2 --> triage -->|propose_action| challenger -->|raise_concern| person
```

`propose_action` takes only a permitted step. `raise_concern` can add a hold. No tool releases a hold, approves or rejects. An agent can cite a fact only after a tool returned it. A wrong field, an unknown tool or too many calls ends the agent, and the fixed rules choose instead.

An agent needs at least two AI calls: one to read and one to answer. A case on hold therefore uses four or more.

### The same flow in other engines

Under **Technical settings**, open **For developers: framework replay**. It compares this flow in plain Python, LangGraph and Google ADK: matching runs, holds, broken handoffs, monitor notes, stops for a person, and speed. [How it is measured](AGENT_ENGINES.md). [Results with a real AI model](LIVE_AI_RESULTS.md).

## What we took from the articles

### Anthropic: multi-agent research system

[The article](https://www.anthropic.com/research/multi-agent-research-system) describes agents that research open questions.

| Idea | In HydroShield |
| --- | --- |
| A lead agent saves its plan | The coordinator saves a typed plan before any other step. It is a fixed rule, not an AI |
| Agents work in parallel | Evidence and camera status are read together, each with a time limit. An agent can call several tools at once |
| Match effort to the task | Rules only, one AI agent, or two. Each run has a token limit |
| A separate citation step | A fixed check drops claims that their source doesn't support |
| Clear jobs for each agent | Each agent card lists its purpose, inputs, outputs and limits |
| Start testing with about 20 cases | 24 cases: 22 synthetic and 2 public satellite scenes |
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
| Core | The hold, the effort, open concerns and the case facts | 6,000 |
| Recall | Earlier runs of the same case, only when an agent asks | 800 |
| Archive | Demo scenarios, only when an agent asks | 2,400 |

Agents can't edit holds, decisions or receipts. The trace shows how much of each tier was used. Not used: agents that rewrite their own core memory, because an agent could then change the facts it is judged on.

### Hamel Husain: evals

[The article](https://hamel.dev/blog/posts/evals/) describes three levels.

| Level | In HydroShield |
| --- | --- |
| 1. Fast checks on every change | 24 cases and fixed checks, part of the normal test suite |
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
