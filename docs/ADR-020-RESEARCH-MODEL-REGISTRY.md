# ADR-020: Show the research satellite model through Flask

**Status:** implemented locally on 16 December 2026. The Hugging Face page is public, and the owner approves each download.

## Context

[ADR-019](ADR-019-SEGFORMER-OPTICAL-TRAINING.md) kept ONNX serving off because the trained model lost to the MNDWI index, 17.14% against 76.54% water IoU. The product still needs to show how a trained model would reach a decision.

## Decision

- Hugging Face Hub stores research models. The product loads one exact revision and checks its SHA-256. The local folder is the fallback and must have the same hash.
- The Flask agent service may run a research model on approved example scenes. There are no uploads.
- Every result is labeled `RESEARCH_ONLY`. A satellite scene stays on hold, and neither the model nor the AI can release it.
- The signed-release checks in FastAPI do not change. A model needs to pass its comparison and those checks before it can support a real case.

## Consequences

This changes ADR-019 for display only. NVIDIA's license limits the weights to noncommercial use, so a commercial product needs a base model with different terms.
