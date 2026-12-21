# Use HydroShield from another AI app (MCP)

The Model Context Protocol (MCP) lets an AI app on your computer call HydroShield. The server runs on your computer only. The public site has no MCP server.

It can read cases, run a review and find research. It can't approve, reject or clear a hold, because no tool for that exists. A person decides on the dashboard.

## Set it up

To connect a public service inside HydroShield, follow [Connect a plugin](#connect-a-plugin). To use HydroShield from an external desktop app, open [Plugins](http://localhost:8765/#plugins) and choose **Use in another app** to copy an analyst configuration for a Mac with the project under `~/Desktop/HydroShield`. For another folder or account, use the manual settings below. After restarting the client, try `list_cases` before starting a review.

1. Start HydroShield with `bash scripts/run_demo.sh`.
2. Add this to your app's MCP settings. In Claude Desktop, open **Settings**, then **Developer**, then **Edit Config**. Replace `/path/to` with your own folder.

```json
{
  "mcpServers": {
    "hydroshield": {
      "command": "bash",
      "args": ["/path/to/HydroShield/scripts/run_mcp.sh"],
      "env": {"HYDROSHIELD_MCP_ROLE": "analyst"}
    }
  }
}
```

   Set the role to `operator`, `analyst`, `supervisor` or `energy`. Without one, every tool that calls HydroShield is refused.

3. Restart the app and ask it to review INTAKE-02.

For a client that uses HTTP, run `HYDROSHIELD_MCP_ROLE=analyst bash scripts/run_mcp.sh --http` and connect to `http://127.0.0.1:8791/mcp`. It accepts connections from this computer only. Any program on this computer can connect, so stop it when you finish.

Don't put an AI key in these settings. Reviews started here use the fixed rules, unless the agent service was started with its own key.

## Plugins and API previews

The local dashboard groups plugins by flood, water quality and satellite work. Each **Preview API** reads one same-origin endpoint. Copy its URL to use it from a client with the same access. The dashboard displays only selected fields. A raw response can contain additional case or service details.

| Preview | GET path | Displayed fields |
| --- | --- | --- |
| River levels | `/agents/api/duty/FLOOD-01` | Time and level in metres for the synthetic gauge |
| Intake turbidity | `/demo/intake/state` | Synthetic case ID, scheduled sensor readings in NTU, gaps and rule outcome |
| Satellite scenes | `/agents/api/state` | Sample scene IDs marked for research only |

The **MCP directory** is a curated snapshot of third-party listings. **Popular** sorts by the GitHub repository's stars, breaking ties by release date. **New and noteworthy** sorts by the Registry publication date of each selected version. The date under the listings records when metadata was collected. Neither ranking measures installations or scientific quality.

The dashboard makes no third-party requests to browse, search or copy an endpoint. Following a source link opens that provider's page. Adding an endpoint in an MCP client sends future requests to that provider. Review the provider's permissions, terms, costs and data handling first. Never send private utility data. External results cannot change cases, holds or decisions.

### Connect a plugin

1. Open [Plugins](http://localhost:8870/#plugins) on the persistent local dashboard. Choose **Water-quality analyst** from the sign-in menu. Selecting **Connect** while signed out opens that menu.
2. Choose **Connect** on an MCP card. HydroShield initializes the provider and checks that it offers the required tool. No key or external app is needed. Select the plugin name to inspect the destination and test description.
3. Choose **Test**. Only the fixed public example below is sent. A successful card shows **Test passed** with the result. If the service is busy or rate limited, wait before trying again.
4. Choose **Disconnect** to clear the result and stop future reconnects, even if the plugin is idle. For a provider that issues a session ID, HydroShield requests remote closure. A warning tells you if the provider did not confirm.

| Plugin | Read-only MCP call | Result on the card |
| --- | --- | --- |
| Earthdata | `get_collections` for GPM IMERG, limit 1 | Total matching collections |
| Open-Meteo Flood | `get_river_discharge` on our own server, Blumenau, one day | Dated discharge forecast in m³/s |
| Water Quality Portal | `count_turbidity_results` on our own server, Maryland, January 2025 | Number of turbidity results |

The results check connectivity only. They never become case evidence. Each successful **Connect** remembers that plugin for this browser and demo account. After five idle minutes, the card shows **Idle**. Returning to HydroShield or opening Plugins automatically reconnects saved choices. A reconnect only checks the provider and available tools. It leaves **Test** to you. If a provider fails, use **Reconnect** now or return later. The dashboard does not retry in a loop.

A status read never opens a provider session. Reconnection uses the same signed, same-origin checks as a manual connection and accepts no URL, tool or arguments. The browser holds an opaque HttpOnly cookie for each saved choice. A matching server record lasts up to one year. Sign-out or switching roles closes the active connection. The same demo account can resume after signing back in. Clearing cookies removes the browser's choices. The [persistent local cluster](ADR-024-LOCAL-REPLICAS.md) stores preferences in Redis across restarts. The optional single-process demo keeps them in memory until that server exits.

### Update the directory

Use the [official MCP Registry API](https://modelcontextprotocol.io/registry/registry-aggregators) for discovery. Search for a topic such as [flood](https://registry.modelcontextprotocol.io/v0.1/servers?search=flood&version=latest), then verify the exact namespace and remote URL against the publisher. Broad text searches also return unrelated results. The dashboard only includes manually selected services.

From the repository root, run `.venv/bin/python scripts/refresh_plugin_catalog.py` and compare the output with [plugin-registry.js](../frontend/demo/plugin-registry.js). The [refresh script](../scripts/refresh_plugin_catalog.py) reads the latest active versions by exact name and the star counts for three fixed repositories. It prints a proposed snapshot only. Review any version or permission changes before updating the file. If a request fails, keep the last reviewed snapshot. Rebuild with `bash scripts/run_demo.sh --keep`. Run `npm --prefix frontend test` and `.venv/bin/python -m pytest tests/test_plugin_catalog.py tests/test_plugin_connections.py tests/test_plugins_browser.py` with Playwright and Chromium installed.

### A paid service to test

Keep discovery and local previews free. Ask a utility team whether it would pay for a managed connector to one approved data source, with access controls, version checks, audit exports and support. Test a fixed setup fee and a recurring maintenance fee against their existing integration costs. The demo has no billing, paid ranking or validated revenue.

## Tools

| Tool | What it returns |
| --- | --- |
| `list_cases`, `get_case` | The synthetic cases, their facts, state and permitted steps |
| `run_review` | The plan, steps, suggested action and trace ID. The run then waits for a person |
| `get_run` | The trace of an earlier review |
| `search_scenarios` | Matching demo scenarios and policies |
| `list_cards` | What is waiting for a person |
| `get_receipt` | The receipt, once a person has decided. Needs the `supervisor` role |
| `propose_handoff` | Who the case should go to. Nothing is sent or recorded |
| `search_research` | Water papers from arXiv: titles, authors, dates and links |
| `get_river_discharge` | One-day river discharge forecast at the Blumenau site, from Open-Meteo |
| `count_turbidity_results` | How many turbidity results a fixed US Water Quality Portal query holds |

Every tool has a strict Pydantic schema for input and output. An unknown argument is refused. The resources are `hydroshield://scenarios`, `hydroshield://agents/{agent}`, `hydroshield://contracts` and `hydroshield://contracts/{name}`. The prompt `review_case` reviews one case and prepares it for a person.

To decide a run made here, open **Technical settings**, then **Agentic actions**. Under **Run history**, select the run's steps, then **Open for a decision**.

A run started here appears in the dashboard's history only when both use the same local records, which is the case with `run_demo.sh`.

## Research from arXiv

`search_research` is outside reading for an analyst. Every answer is labelled `EXTERNAL_RESEARCH`. Papers may not be peer reviewed. Nothing from arXiv reaches a case, the review agents or the Hydro chat, and a test checks this.

It sends only your search words to arXiv, at most one request every three seconds, and keeps each answer for a day in `tmp/research/`. HydroShield uses its own small reader. The existing [arxiv-paper-mcp](https://github.com/daheepk/arxiv-paper-mcp) project has a suitable licence (MIT), but one of its tools returns made-up trend data. Thank you to arXiv for use of its open access interoperability.

## Public readings for the plugins

The Flood and Water Quality plugins on the Plugins page use `get_river_discharge` and `count_turbidity_results` on this server, at `http://127.0.0.1:8791/mcp`. Each takes no arguments. The server calls `flood-api.open-meteo.com` and `www.waterqualitydata.us` itself, with fixed requests, no redirects, 9 seconds and 512 KB at most. Nothing from a case, a person or the browser is sent. Each answer is labelled `EXTERNAL_CONTEXT` and carries one number. It never decides a case, sets or clears a hold, or feeds a decision. Flood data: Open-Meteo, CC BY 4.0; the free API is for non-commercial use. Samples: Water Quality Portal (USGS, EPA, NWQMC), US sites only.

The code is in `backend/agents_mcp.py`, `backend/research_arxiv.py` and `backend/public_data.py`. The separate [indicator study server](MCP_INDICATORS.md) is unchanged.
