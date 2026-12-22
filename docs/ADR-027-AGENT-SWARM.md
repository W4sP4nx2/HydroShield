# ADR-027 · A swarm of specialist agents

Decision recorded on 22 December 2026. Local branch only. Tried with one small [local model](OWN_MODEL_SERVER.md), and with no paid provider yet.

## Decision

No single AI agent searches, reasons, acts and answers any more. Each job has its own agent, and code connects them.

| Before | Now |
| --- | --- |
| Triage searched the scenarios, reasoned and chose a step | A research team searches. Triage only reasons and chooses |
| Hydro was one search and one AI call | A planner, up to three specialists, a writer and a critic |
| One model did everything | The planner and specialists may use a smaller model |

```mermaid
flowchart LR
  accTitle: How the Hydro team answers a question
  accDescr: The question and the last turns go to the planner. The tool router tells the planner which sources this question may use. Specialists search the local files, the record log, public data or arXiv side by side. The writer answers from what they kept. The critic accepts the answer or sends it back once. Code then checks it.
  question[Question] --> planner
  turns[(Short-term memory<br/>last turns)] --> planner
  router{{Tool router<br/>code}} --> planner
  planner --> files[Rules, cases, operations,<br/>background] & records[Records] & gauges[Public data] & papers[Papers]
  files <--> index[(Local files<br/>Qdrant)]
  records <--> log[(Long-term memory<br/>record log)]
  gauges <--> public[USGS, Open-Meteo]
  papers <--> arxiv[arXiv, off by default]
  files & records & gauges & papers --> writer --> critic --> answer[Answer with sources]
  critic -->|once| writer
```

## What makes the retrieval agentic

A specialist searches, judges each section, and may search once more with better words. It returns section numbers only, so it can't invent a fact or a source.

## Limits that code keeps

| Limit | Case review | Hydro |
| --- | --- | --- |
| Tokens | 5,000 for research, inside the 12,000 of the run | 9,000 |
| Time | 12 seconds for research, inside the 30 of the run | 30 seconds |
| Specialists | 2 | 3 |
| Searches for each specialist | 2 | 2 |
| Drafts | None | 2 |

- No agent can release a hold, and none can say that water is safe.
- Code discards an answer with a number, a case name or a verdict that its sections don't hold, even if the critic accepts it.
- A case named in the question is always looked up, whatever the planner chose.
- The router offers only the sources that a question may use. The planner never sees the others.
- Records come from the same visitor only, and need a role that may read them.
- Outside data reaches Hydro only. It never reaches a case, a rule or a hold.
- Questions and search words are not saved. A run keeps counts.

## A rule that changed

Until now, arXiv never fed the Hydro chat. It now can, but only when the server has `HYDROSHIELD_OUTSIDE_SEARCH=1`, because the search words then leave the server. It still never feeds a case.

## Costs

A Hydro answer took one AI call. It now takes at least four: planner, one specialist, writer and critic. A review takes two or more extra calls. A free key reaches its limit sooner, and answers take longer.

## The model

The team works with OpenRouter, Gemini, Groq or a private model on [your own server](OWN_MODEL_SERVER.md). A question that tries to change Hydro's instructions gets no AI.

## Not built

General web search, enterprise search and cloud storage each need an account and a choice of what may leave the server. Each one would be a new specialist and one tool in `backend/agents/sources.py`.
