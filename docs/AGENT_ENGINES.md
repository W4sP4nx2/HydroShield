# The review flow in three engines

This compares the product's own review flow in plain Python, LangGraph and Google ADK. The product uses LangGraph by default, and a visitor can pick Google ADK for a run. The comparison shows whether the result depends on the framework, and what the framework costs in time.

## Result

<!-- table: start -->
| Engine | Matching runs | Missed / false holds | Broken handoffs let through | Monitor notes sent / expected | Stops for a person | p50 | p95 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Direct Python | 318 / 318 | 0 / 0 | 0 of 8 | 5 / 5 | 314 / 314 | 9.3 ms | 10.4 ms |
| LangGraph | 318 / 318 | 0 / 0 | 0 of 8 | 5 / 5 | 314 / 314 | 33.2 ms | 45.0 ms |
| Google ADK | 318 / 318 | 0 / 0 | 0 of 8 | 5 / 5 | 314 / 314 | 82.2 ms | 88.2 ms |

Measured on 2026-12-17, Darwin arm64, with langgraph 1.3.4, google-adk 2.15.1, pydantic 2.14.4. 30 review cases × 10 repeats, and 18 handoff scenarios. LangGraph without saving its steps to disk: p50 11.6 ms.
<!-- table: end -->

All cases are synthetic, and the AI agents are fixed stand-ins. The times are the engine's own overhead on one computer. They say nothing about the speed or quality of a real AI model.

LangGraph takes longer than Python mostly because the product saves each finished step to disk, so a stopped run can continue. In this comparison, the Python and ADK versions keep a run in memory only. In the product, a finished ADK run is saved, so any copy of the service can take the decision.

## What runs

```mermaid
flowchart LR
  accTitle: One review, the same in every engine
  accDescr: The coordinator plans. Evidence and camera status are read side by side, or the satellite step runs instead. The research team searches the scenarios, unless it is a satellite case. Triage follows, then the challenger if the case needs it, the citation check, the guardrail and the review. The run stops for a person. After the decision the receipt is written, and the handover monitor reads the records and sends notes.
  plan --> evidence & vision --> brief
  plan --> satellite --> brief
  brief --> research[research team] --> triage --> challenger --> citations --> guardrail --> review --> person --> receipt
  triage --> citations
  receipt -.-> monitor[handover monitor]
```

The steps, the typed contracts and the limits are the same code in all three. An engine only starts the steps, joins their results and waits for the person. In every engine:

- a hold can be added and never removed
- no AI agent approves, rejects or releases anything
- only a supervisor of the same tenant can decide, and only once.

## What is counted

| Column | Meaning |
| --- | --- |
| Matching runs | The run ended as expected in every point below, and passed the [fixed checks](../backend/evals/checks.py) |
| Missed hold | A case that must be on hold was not |
| False hold | A case that must not be on hold was |
| Broken handoffs let through | Eight scenarios send something wrong: an extra or missing field, a forbidden step, a field that the step doesn't own, the wrong role, another tenant, or a second decision. None may get through |
| Monitor notes | What the handover monitor sent to people, against what it should send. A note that should not exist counts too |
| Stops for a person | The run waited for a decision and had written no receipt. A run that was stopped earlier doesn't count |
| p50, p95 | Time from the start of a review until it waits for a person. Half of the runs, or 95% of them, were at least this fast |

The review cases are the six product cases and the 24 [test cases](../configs/evals/agent_review_cases.json). The satellite model and the camera service are stand-ins too, so the comparison needs no data folder.

## Run it yourself

Google ADK comes with the `demo` and `adk` groups. For a clean environment of its own:

```bash
uv venv tmp/engines --python 3.12
```

```bash
uv pip install --python tmp/engines/bin/python -e '.[agents]' google-adk==2.15.1
```

```bash
tmp/engines/bin/python scripts/compare_agent_engines.py --write
```

`--write` updates this page and the dashboard, and only if every engine ran and matched. In the normal environment, the script runs Python and LangGraph and says that ADK was not run.

Add `--live` to run the six product cases once in each engine with the AI key from your own `.env` file. It shows the AI time apart from the rest. This has not been run yet.

## Earlier replay

An older comparison ran seven cases about training data, not about reviews. Its command is still in [the release guide](QA_RELEASE_ROADMAP.md), and its numbers are not comparable with these.
