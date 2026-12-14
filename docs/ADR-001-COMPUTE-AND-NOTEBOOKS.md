# ADR-001: local source of truth and notebook orchestration

Status: accepted  
Date: 2026-11-27

Deployment amendment: ADR-011 supersedes this record wherever it treats the
8 GB Mac as a product target. The machine remains a `local-research` profile.

Accelerator amendment: ADR-007 makes Colab NVIDIA GPU the canonical public
vision runtime and keeps Kaggle as an alternate. The source-of-truth and thin
notebook decisions below remain active.

## Context

HydroShield began development on an 8 GB Mac with a zero-dollar training
budget. Jupyter notebooks are useful for inspection and experiment narrative,
but notebook cells can be executed out of order and hidden state can undermine
reproducibility. A notebook is also not a GPU substitute: compute availability
comes from the runtime on which the kernel executes.

## Decision

1. The local repository is the source of truth for Python modules, configs,
   contracts, tests, manifest schemas/examples, and reports. Real manifests are
   controlled run artifacts outside Git because paths and identifiers can be
   sensitive.
2. Notebooks are thin orchestration and evidence documents. They import tested
   `.py` functions and do not contain a second implementation of the pipeline.
3. Local notebooks perform data audits, classical/tabular baselines, tiny
   CPU/MPS smoke tests, report rendering, and thesis evaluation. Small training
   slices may run locally, but full vision training is not the default on the
   8 GB Mac.
4. Colab NVIDIA GPU is the canonical zero-cost accelerator for the public
   vision experiment; Kaggle GPU remains an alternate. The notebook exports
   only revision-linked reports, safetensors/ONNX candidates, calibration data
   and checksums back to controlled storage.
5. Colab TPU, QLoRA and NVIDIA TensorFlow/Keras notebooks are archived
   experiments, not active MVP paths. The TensorFlow branch is a framework
   ablation and does not replace the PyTorch SegFormer or ONNX edge authority.
6. Private utility data may enter a remote accelerator only after written authorization names
   that environment, purpose, retention period, and permitted outputs. Otherwise
   use public data or an approved private runtime.
7. Every active notebook must execute top-to-bottom from a clean kernel, pin the
   repo revision and data manifest hash, record environment/package versions,
   and fail when expected artifacts or hashes differ.
8. Each real run manifest records SHA-256 digests, authorization status, label
   provenance, quality/quarantine state, group ownership and split rationale.
   Remote compute receives only public, sanitized or explicitly authorized data.
9. A deterministic pre-training review binds data, split, mission, capability,
   and human decisions to one HydroShield Git revision. Notebook fixtures may
   exercise this gate but can never authorize training.
10. Google ADK may later route an isolated read-only review worker. It is not an
    edge dependency or decision authority; the Python gate revalidates every
    handoff. See [the pre-training review](PRETRAINING_MULTI_AGENT_REVIEW.md).

## Consequences

- `.ipynb` replaces neither production modules nor remote accelerators.
- CI tests `.py` modules; notebooks demonstrate their use and capture bounded
  outputs.
- Colab/Kaggle availability, session limits, data-upload permissions, and reproducible
  artifact return remain operational risks.
- Local-only development can close contract, metric, and workflow gaps now, but
  cannot produce the target-site model or field-impact evidence by itself.

## Basis

The [Jupyter documentation](https://docs.jupyter.org/en/stable/what_is_jupyter.html)
describes notebooks as documents combining code, narrative, and outputs.
Published reproducibility research has found that many notebooks do not execute
successfully without additional environment and dependency controls:
[Pimentel et al., *A large-scale study about quality and reproducibility of Jupyter notebooks*](https://pmc.ncbi.nlm.nih.gov/articles/PMC8106381/).
