# Contributing to HydroShield

HydroShield is a controlled research architecture. Keep changes small,
revision-bound and honest about the difference between fixture, proxy, target
and pilot evidence.

## Start from the canonical documents

- [Technical guide](docs/TECHNICAL_GUIDE.md)
- [Product requirements](docs/PRODUCT_REQUIREMENTS.md)
- [Critical two-pipeline ADR](docs/ADR-004-TWO-PIPELINE-ARTIFACT-HANDOFF.md)
- [Repository rules](AGENTS.md)

## Environment boundaries

- Run development and training code from the repository root in `.venv`.
- Run the edge API in `.venv-edge` using
  `backend/requirements-edge.txt`; do not install Torch, Transformers, Gemini,
  or agent frameworks there.
- Install optional Gemini/ADK dependencies only in `.venv-agents` using
  `docs/notebooks/requirements-agents.txt`.
- Check the worker with `npm --prefix frontend test` and the [terminal](frontend/terminal/README.md) with its own TypeScript and command tests. Keep both independent of external keys.



Exact setup commands are in the
[technical guide](docs/TECHNICAL_GUIDE.md#how-to-run-this-project).

## Before submitting a change

```bash
source .venv/bin/activate
pytest -q tests/test_documentation_links.py
pytest -q
```

Add focused tests for new behavior and for the negative path. Do not invent
directories, coverage claims or commands that are absent from the repository.

## Security and data rules

- Never commit `.env`, credentials, raw utility data, real manifests, model
  binaries or generated release artifacts.
- Read credentials with Python `os.environ`; never expose a secret in frontend
  environment variables, notebooks, logs or fixtures.
- Preserve source authority, UTC time, basin, jurisdiction, station, revision,
  quality and provenance through every handoff.
- Reject cross-scope evidence before retrieval and model/formatter calls.
- Keep plant integrations read-only. A model or agent must not publish, approve
  a release, mutate policy, or issue an operational command.

## Documentation rules

- Update the accepted ADR when an architecture decision changes.
- Give every complex diagram a short alternative, Mermaid `accTitle` and
  `accDescr`, plus an adjacent structured long description.
- Link new canonical documents from `README.md` or an existing index.
- State whether every result is fixture, proxy, target, shadow-pilot or field
  evidence.

## Pull-request evidence

Describe the changed contract, the affected pipeline, migration or rollback
needs, tests run, and any claim that remains unproven. A passing fixture suite
does not authorize training or pilot release.
