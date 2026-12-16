# Use HydroShield from another AI app (MCP)

The Model Context Protocol (MCP) lets an AI app on your computer call HydroShield. The server runs on your computer only. The public site has no MCP server.

It can read cases, run a review and find research. It can't approve, reject or clear a hold, because no tool for that exists. A person decides on the dashboard.

## Set it up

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

Every tool has a strict Pydantic schema for input and output. An unknown argument is refused. The resources are `hydroshield://scenarios`, `hydroshield://agents/{agent}`, `hydroshield://contracts` and `hydroshield://contracts/{name}`. The prompt `review_case` reviews one case and prepares it for a person.

To decide a run made here, open **Technical settings**, then **Agentic actions**. Under **Run history**, select the run's steps, then **Open for a decision**.

A run started here appears in the dashboard's history only when both use the same local records, which is the case with `run_demo.sh`.

## Research from arXiv

`search_research` is outside reading for an analyst. Every answer is labelled `EXTERNAL_RESEARCH`. Papers may not be peer reviewed. Nothing from arXiv reaches a case, the review agents or the Hydro chat, and a test checks this.

It sends only your search words to arXiv, at most one request every three seconds, and keeps each answer for a day in `tmp/research/`. HydroShield uses its own small reader. The existing [arxiv-paper-mcp](https://github.com/daheepk/arxiv-paper-mcp) project has a suitable licence (MIT), but one of its tools returns made-up trend data. Thank you to arXiv for use of its open access interoperability.

The code is in `backend/agents_mcp.py` and `backend/research_arxiv.py`. The separate [indicator study server](MCP_INDICATORS.md) is unchanged.
