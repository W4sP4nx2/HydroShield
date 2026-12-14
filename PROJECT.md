# HydroShield project reference

HydroShield is a local-first, read-only possible-water-quality-incident
decision-support thesis. It validates separately governed sensor, SCADA,
laboratory, camera, climate and policy evidence; uses public GPM/Sentinel
observations as a core climate-context ablation under ADR-005; creates an exact-scope case;
and gives cited evidence to a qualified operator. It does not diagnose a
contaminant, declare compliance, or control equipment.

The canonical build and run instructions are in the
[`technical guide`](docs/TECHNICAL_GUIDE.md). Do not copy commands from older
experiment notes.

## Architecture

The accepted pattern is two pipelines joined only by a signed release bundle:

1. offline evidence qualification, baseline/model evaluation and promotion;
2. fail-closed case evaluation, optional scoped retrieval/formatting, operator
   review and frozen pilot metrics.

See [`ADR-004`](docs/ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md) and the
[accessible diagrams](DIAGRAMS.md).
The public satellite-context decision and its non-contamination boundary are in
[`ADR-005`](docs/ADR-005-CORE-PUBLIC-SATELLITE-CONTEXT.md).

## Repository boundaries

| Location | Responsibility | Dependency rule |
| --- | --- | --- |
| `src/hydroshield/` | Data contracts, equations, evaluation, training utilities and domain logic | Training libraries are permitted only in development/training environments. |
| `backend/app/` | FastAPI, release validation, deterministic cases, optional ONNX, Qdrant and loopback Ollama | No PyTorch, Transformers, Gemini SDK or agent framework. |
| `frontend/` | Review interfaces | Static dashboard, synthetic demo worker and [TypeScript terminal](frontend/terminal/README.md). Keep credentials out of the browser. |
| `configs/` | Versioned examples and frozen decision inputs | Examples are not approved target artifacts. |
| `tests/` | Deterministic contract, failure-path and documentation-link tests | Fixtures prove implementation behavior, not field performance. |
| `docs/` | ADRs, controlled runbooks, evidence limits and research sources | New canonical documents must be linked from `README.md`. |

## Technology boundary

- Development/training: Python 3.12, NumPy, OpenCV, pandas, scikit-learn,
  PyTorch and Transformers.
- Edge service: Python 3.12, FastAPI, Pydantic, ONNX Runtime, OpenCV and
  embedded Qdrant/FastEmbed.
- Optional formatter: loopback-only Ollama after deterministic gates.
- Optional advisory reviewer: isolated Gemini worker in Pipeline A; aggregate
  packet only, no tools or approval authority.
- Use the [local dashboard](README.md#start-with-the-local-demo) or terminal for synthetic review. The worker exposes only `POST /api/demo` as a product API.

## Supported checks

From the repository root:

```bash
source .venv/bin/activate
pytest -q tests/test_documentation_links.py
pytest -q
```

For the edge startup, environment separation, endpoint table and expected
`NOT_READY` behavior, follow the
[`technical guide`](docs/TECHNICAL_GUIDE.md#how-to-run-this-project).

## Security and evidence decisions

- Credentials come from the process environment; `.env` remains local and
  ignored by Git.
- The signed release bundle is mandatory before analysis is enabled.
- Exact basin and jurisdiction filtering precedes vector similarity.
- Models and formatters cannot publish, mutate policy, or control equipment.
- Fixture passes, public proxy scores and health checks are not target or pilot
  results.

See
[`ADR-003`](docs/ADR-003-SECURITY-RESILIENCE-AND-RAG-READINESS.md),
[`ADR-004`](docs/ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md), and the
[`claim ledger`](docs/research/EVIDENCE_CLAIM_LEDGER.md).
