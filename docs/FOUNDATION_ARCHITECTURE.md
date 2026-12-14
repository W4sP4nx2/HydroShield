# Accessible optional-vision foundation diagram

> Scope note (2026-11-27): this document describes the optional camera research
> subsystem. The canonical product can open a `WATER_QUALITY_INCIDENT` from
> a frozen IoT/SCADA anomaly trigger or approved abnormal laboratory evidence
> without a camera. See
> `docs/PRODUCT_REQUIREMENTS.md` and `DIAGRAMS.md` for the product architecture.

The mathematical and literature basis for the optional teacher–student path is
documented in
[`research/LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md`](research/LITERATURE_REVIEW_EQUATIONS_AND_FOUNDATION_MODEL.md).

This page follows the [W3C WAI guidance for complex images](https://www.w3.org/WAI/tutorials/images/complex/): the figure has a short description and an adjacent structured long description. The long description is authoritative when a renderer does not expose Mermaid accessibility metadata.

<figure role="group" aria-labelledby="foundation-caption">
<figcaption id="foundation-caption"><strong>Figure 1: HydroShield evidence-producing model path.</strong> A permissioned public mask dataset imported into Colab GPU passes manifest, leakage, training, evaluation, and fixed ONNX parity gates before the existing Mac edge runtime can be measured. <a href="#foundation-long-description">Read the full structured description below.</a></figcaption>

```mermaid
flowchart TB
    accTitle: HydroShield data, evaluation, training, and edge evidence path
    accDescr: Public image-mask pairs on an authorized Colab NVIDIA GPU pass a manifest and leakage audit. Reusable training hooks produce a candidate. Segmentation metrics, visual review, and ONNX parity guard release to the existing Mac runtime. Target-site evidence remains required for deployment.

    subgraph K["Free accelerator research plane: Colab NVIDIA GPU"]
        D["Permitted public image-mask data"] --> M["Manifest builder"]
        M --> C{"Data contract passes?"}
        C -->|No| F["Fix paths, labels, license, metadata, or grouping"]
        F --> M
        C -->|Yes| L{"No group or duplicate split leakage?"}
        L -->|No| F
        L -->|Yes| O["Ten-image overfit and gradient checks"]
        O -->|Fail| F
        O -->|Pass| T["SegFormer-B0 warm training"]
        T --> E["Held-out mask evaluator"]
        E --> H{"Metrics plus fixed and worst-mask review acceptable?"}
        H -->|No| F
        H -->|Yes| X["Fixed FP32 ONNX export: logits plus embedding"]
        X --> P{"Named-output parity passes recorded tolerance?"}
        P -->|No| X
    end

    P -->|Yes and release owner approves| R["Versioned candidate artifact"]

    subgraph MAC["Existing 8 GB Mac edge plane"]
        R --> FQ{"Shared frame quality guard passes?"}
        FQ -->|No| SD["SENSOR_DEGRADED; bypass model and synthesis"]
        FQ -->|Yes| I["Existing ONNX CPU segmenter"]
        I --> Q["Existing scoped evidence and audit gate"]
        Q --> B["Latency, RSS, review-load report"]
    end

    B --> S{"Target fixed-camera evidence available?"}
    S -->|No| N["MVP pipeline evidence only; not production-ready"]
    S -->|Yes| V["Target-site evaluation and human release decision"]
```

</figure>

<details id="foundation-long-description" open>
<summary><strong>Full structured description of Figure 1</strong></summary>

## Purpose

The diagram distinguishes code readiness from evidence readiness. It starts with permitted public image-mask data imported into a Colab GPU runtime and ends either with an MVP engineering result or, only after target-site evidence and human approval, a deployment decision.

## Nodes and directional flow

1. **Permitted public image-mask data** feeds the **Manifest builder**. No dataset downloader is part of the repository foundation.
2. The **Data contract** checks file paths, explicit mask-label mappings, source revision, license record, site and grouping metadata, and split names. A failure loops through correction and back to the builder.
3. The **Leakage gate** checks that groups do not span splits and optionally checks byte-identical and visually identical frames across splits. A failure follows the same correction loop.
4. Passing data enters the **Ten-image overfit and gradient checks**. The check requires exactly ten real image-mask pairs, finite nonzero gradients, and comparison with all-background and all-water masks. A failure returns to diagnosis rather than starting full training.
5. Passing the overfit check permits **SegFormer-B0 warm training**. Reusable Python modules contain the logic; the Colab and alternate Kaggle notebooks only orchestrate it. The canonical run uses CUDA mixed precision and manifest-bound resumable checkpoints.
6. The **Held-out mask evaluator** reports water IoU, class mIoU, boundary F1 at a recorded tolerance, pixel waterline error, calibration, conformal review load, and dry-scene false positives when the required inputs exist.
7. The **Human evidence gate** combines metrics with fixed examples and worst-mask overlays. Quantitative results alone do not approve a candidate.
8. An acceptable candidate becomes a **fixed FP32 ONNX export** with input shape `1 × 3 × 512 × 512` and named `logits` and `embedding` outputs.
9. The **Parity gate** compares the reference and ONNX arrays under a tolerance recorded for that exact export type. A failure returns to export diagnosis.
10. Only a passing candidate approved by the release owner becomes a **Versioned candidate artifact**.
11. On the Mac, the shared frame guard rejects corrupt, flat, or blown-out input as **SENSOR_DEGRADED** before ONNX or synthesis. Passing input continues to the existing **ONNX CPU segmenter** and **scoped evidence and audit gate**. The repository does not create a second inference or API path.
12. The Mac produces a **Latency, RSS, and review-load report**. These values must be measured on the named hardware.
13. The final decision asks whether target fixed-camera evidence exists. Without it, the result is MVP pipeline evidence only. With it, target-site evaluation and a human release decision may assess deployment.

## Current status

The [camera reference](BASELINE.md) used frozen weights. The [MaSTr1325 review](MASTR1325_DUPLICATE_REVIEW_GATE.md) still requires human decisions for 22 groups covering 63 images. The earlier exploratory bundle cannot authorize supervised training. Refreeze the split and obtain authorization before running the controlled GPU experiment.

The [satellite experiment](SATELLITE_EVALUATION.md) has separate weights and labels. The candidate failed its spectral comparison and remains outside serving.

</details>
