# HydroShield AI: vision-subsystem problem and architecture

> Scope note (2026-11-29): this earlier vision-centered analysis is retained as
> subsystem background. It does not define the current product trigger. The
> canonical PRD makes camera evidence optional for water-quality incidents and
> uses acknowledgement time plus false reviews per station-day as the headline
> outcomes. The first validation use case is one heavy-rainfall/flood-related
> period, one treatment-site raw-water turbidity rule and one duty-operator
> acknowledgement workflow. Vision remains a later ablation.

**Status: architecture and release plan, not a production-readiness claim.**

The reusable manifest, evaluation, training-hook, and parity foundations are now implemented but have not been run on a real public dataset. See the [foundation audit](foundation_audit.md) and the [accessible evidence-path diagram](FOUNDATION_ARCHITECTURE.md).

## What are we trying to solve?

The current product problem is not waterline segmentation. The first problem
hypothesis is that a duty operator at one drinking-water treatment site may
spend material time reconciling a raw-water turbidity signal with sensor health,
SCADA history, maintenance, process, laboratory and procedure records during a
heavy-rainfall or flood-related period. Whether this is a frequent or costly
problem remains unvalidated until authorized discovery.

The vision subsystem is an optional later source of visible-water context. A
camera image can be misleading: floodwater, muddy water, shadows, glare, wet
roads, seasonal vegetation and camera changes all alter the scene. A plausible
mask or confident text is therefore neither a contamination label nor evidence
that the first operator workflow improves.

For the first MVP, HydroShield aims to produce one traceable, read-only case on
an 8 GB Mac after the turbidity trigger and supplied evidence pass configured
checks. Optional satellite or camera observations may add context; otherwise
their absence is explicit and does not block the core case. The intended
response is human review. HydroShield is not an autonomous flood-control system,
contamination detector or substitute for verified gauges, approved laboratory
methods and local procedures.

The design moves model development to an offline training environment and keeps
edge inference lightweight. The $0 training budget and free Kaggle T4 x2
availability are planning constraints, not a promise of capacity, data rights,
or zero operational costs. Data preparation, human review, storage, electricity,
and ongoing maintenance still require resources.

### Why split the work?

| Approach | Main difficulty | HydroShield response and remaining limitation |
| --- | --- | --- |
| Train a segmentation model only on a small local labeled set | Pixel masks are costly and a small sample can overfit particular sites or conditions. | Use offline foundation-model assistance to draft masks, with independent human verification. The value of the teachers must be demonstrated against simpler baselines. |
| Run multiple foundation models and SAM-2 on every field frame | Compute, memory, and latency may exceed the edge budget. | Train a smaller student offline and run an ONNX export locally. Accuracy and resource use must be measured. |
| Accept pseudo-labels using a fixed confidence cutoff | A model can be confidently wrong on glare, shadow, or unfamiliar sites. | Calibrate uncertainty and review masks; a singleton classification set is not proof that a segmentation mask is correct. |
| Ask a vision-language model to make measurements and alerts directly | Generated numbers and procedures may be ungrounded. | Keep measurements and evidence retrieval in the vision and retrieval pipeline; use local synthesis only after checks and validate its outputs. This does not prove the generated summary is factually correct. |

## Architecture 1: offline development to local inference

**Figure 1 — short description:** The proposed offline pipeline prepares and
checks training masks, trains a compact student, and supplies a versioned model
and calibration artifacts to the local inference service.
[Read the full description of Figure 1](#figure-1-full-description).

```mermaid
flowchart LR
    D[Licensed datasets and verified labels] --> S[Geographic train, calibration, and test splits]
    S --> T[Offline frozen teacher encoders and prototypes]
    T --> G[Teacher uncertainty and domain-shift checks]
    G -->|Accepted for drafting| M[SAM-2 draft masks]
    G -->|Uncertain or unfamiliar| H[Human review]
    H --> M
    M --> V[Mask quality verification]
    V --> B[Train SegFormer-B0 student]
    B --> E[Export ONNX and calibration metadata]
    E --> R[Versioned private artifact registry]
    R --> L[8 GB Mac edge inference]
```

### Figure 1 full description

1. **Input and partitioning:** Licensed datasets and verified labels are divided
   by basin or camera into training, calibration, and geographically held-out
   evaluation groups. The test groups stay out of model selection. Where data
   permits, use separate validation and calibration groups.
2. **Offline teacher:** The proposed teacher combines frozen DINOv2-S, SigLIP-B,
   and ConvNeXt-Tiny representations, with up to five spherical prototypes per
   class. Compare the ensemble with individual encoders and a simple supervised
   baseline before accepting its extra complexity.
3. **Drafting and review:** Teacher uncertainty and a separately evaluated
   domain-shift check decide whether to draft a mask or request review. SAM-2
   masks are drafts; establish a mask-verification process for accepted as well
   as uncertain samples. Review outcomes can feed future training without
   contaminating held-out evaluation data.
4. **Student and export:** Train SegFormer-B0 on verified masks, then export an
   ONNX model and independently calibrated metadata. Release artifacts need
   version, integrity, provenance, preprocessing, class mapping, and compatible
   embedding information. A private registry is a proposed delivery mechanism;
   it is not evidence that the artifacts already exist.
5. **Local inference:** The Mac loads the trusted export for a single edge
   vision pipeline. Heavy teachers, mask generation, and student training remain
   outside the local edge environment.

This offline workflow is a proposal. The repository contains research utilities,
not the complete teacher-to-student training and release pipeline shown above.
The target artifact is small, but its actual size, quality, and runtime are not
established. FP16 conversion and integer quantization are different techniques;
compare compatible FP32, FP16, or INT8 exports on the actual CPU provider rather
than assuming FP16 is fastest or that any specific size will be achieved.

## Architecture 2: edge evidence and operator review

**Figure 2 — short description:** The current edge flow analyzes a local frame,
retrieves basin- and jurisdiction-scoped evidence, and either requests review
or validates a locally generated operator card.
[Read the full description of Figure 2](#figure-2-full-description).

```mermaid
flowchart TB
    F[Local frame and basin and jurisdiction] --> V[ONNX inference]
    V --> O[Mask, shoreline, frame score, optional embedding]
    O --> Q[Scoped SOP and visual precedent retrieval]
    Q --> G{Frame set and evidence checks pass?}
    G -->|No or retrieval fails| H[NEEDS_HUMAN_REVIEW]
    G -->|Yes| L[Local Ollama formats a card]
    L --> C{Schema, citations, and allowed actions valid?}
    C -->|No or synthesis fails| H
    C -->|Yes| A[VERIFIED_ALERT operator card]
```

### Figure 2 full description

1. **Input and vision:** `/analyze` accepts a frame path under the configured data
   root, `basin_id`, `jurisdiction`, and optional camera reference values. A lazy
   ONNX session produces water logits, a mask, an extracted shoreline, a
   frame-level water-presence score and prediction set, and an embedding if the
   export provides one. Missing or incompatible model artifacts cause an HTTP
   503 response; they do not produce an alert or a review response.
2. **Measurement:** The current code computes a pixel waterline and, only when
   both a reference line and a scale are supplied, a height delta. These inputs
   must come from a validated, site-specific camera geometry and reference; a
   contour alone cannot establish a physical water level. Camera movement,
   perspective, obstructions, and uncertainty need operational checks.
3. **Evidence retrieval:** Embedded Qdrant stores SOPs in `domain_sops` and
   reviewed visual incidents in `visual_incidents`. Searches use exact basin and
   jurisdiction filters. SOP text uses a local FastEmbed model; visual search
   uses the ONNX embedding when available. A missing embedding or precedent
   cannot support the current visual evidence gate.
4. **Gate:** The current implementation requires a singleton frame-level
   prediction set, at least one sufficiently similar scoped visual precedent,
   and a sufficiently similar scoped SOP. Empty or multi-label sets, scope
   mismatches, weak or missing evidence, and retrieval failures return
   `NEEDS_HUMAN_REVIEW`. A similarity threshold is a heuristic, not a proven
   out-of-distribution detector or a guarantee of correct retrieval.
5. **Card:** After those checks, a loopback Ollama service receives telemetry
   and retrieved evidence and returns schema-constrained JSON. The gate checks
   that cited SOP IDs were retrieved and recommended actions are verbatim
   allowed actions. Invalid output, unauthorized citations or actions, or a
   synthesis failure returns `NEEDS_HUMAN_REVIEW`; a pass returns
   `VERIFIED_ALERT`. Citation and action checks do not independently verify the
   summary's factual claims or establish that a procedure applies.

`VERIFIED_ALERT` is the existing API status name. It means the implemented
checks passed, not that the waterline, facts, regulatory interpretation, or
operational action has been independently verified. The current gate checks
only the size of the frame-level set, so a singleton `non_water` result also
passes that particular check. The correct operational treatment of such cases
must be defined and tested before deployment.

## Repository map and current state

| Area | Current state | Work still required |
| --- | --- | --- |
| `backend/app/` | FastAPI endpoints, lazy ONNX inference, shoreline extraction, scoped Qdrant retrieval, evidence gate, local Ollama client, and structured response validation are implemented. | Integrate trusted artifacts and validated calibration; establish stronger checks for measurement quality, applicable procedures, summaries, and authorized scope. |
| `src/hydroshield/` | Research utilities include backbones, single-mean class prototypes, ensemble evaluation, and NDWI. | The proposed five-prototype teacher, conformal calibration, SAM-2 drafting, verified-mask pipeline, student training, and export are not established by these utilities. |
| `configs/` | Runtime reference values and research settings describe the intended setup. The edge settings are read from environment variables; YAML is reference configuration. | Replace placeholder thresholds with versioned, evaluated calibration tied to the model and site conditions. |
| `artifacts/` | Artifact directories exist. | Supply a trusted compatible ONNX export, calibration metadata, and reproducible evaluation reports. The default runtime model path is `artifacts/segformer_b0.onnx`. |
| `tests/` | Tests cover edge API behavior, gating, scoped retrieval, model interface, and import boundaries with fixtures or mocks. | Add artifact-backed integration and geographically held-out performance, operational, security, and resource evaluations. |

The project already has `DIAGRAMS.md` and `docs/MVP_ARCHITECTURE.md` with related
ideas. This document makes the current-versus-proposed distinction explicit;
where older claims differ, treat unmeasured claims as hypotheses.

## Gaps to close before a field release

1. **Labels and evaluation:** Record dataset licenses and provenance; group
   related frames by basin and camera; maintain independently reviewed masks and
   hard negatives, including glare, roads, shadow, turbidity, rare floods, and
   seasonal variation. Report performance per site and condition as well as
   overall, alongside false alarms, missed events, and uncertainty intervals.
2. **Calibration and uncertainty:** The current `qhat` default is a placeholder
   applied to the mean of the top decile of pixel water probabilities. Calibrate
   that exact frame-level score against independently labeled frame-presence
   examples, separately from model fitting and final testing. Split conformal
   prediction provides marginal coverage under exchangeability of calibration
   and future examples; it does not ensure per-site coverage, correct contours,
   low false-alarm rates, or protection under distribution shift. The offline
   teacher's calibration does not automatically calibrate the student. Define
   and validate any additional contour and shift checks separately.
3. **Physical measurement:** Validate camera pose, reference line, scale,
   perspective, and drift against a trusted gauge at each site; expose unavailable
   or unreliable height as unavailable and require review. Specify sign, units,
   uncertainty, and recalibration procedures before operational use.
4. **Evidence and authorization:** Populate reviewed, current SOPs and visual
   incidents with provenance and model-version-compatible embeddings. Test
   retrieval relevance and threshold selection on representative examples.
   Basin and jurisdiction filters constrain search results, but caller-supplied
   metadata is not authorization: enforce operator-to-scope access, protect
   stored evidence, and validate administrative writes before wider deployment.
5. **Safe output:** Check the generated summary for unsupported claims, evaluate
   SOP applicability against deterministic business rules, and make review
   ownership and escalation procedures explicit. A model or service outage must
   remain observable and have an operator fallback; a missing model currently
   returns HTTP 503 rather than a review card.
6. **Performance and release:** Benchmark on the actual 8 GB Mac using specified
   input sizes, concurrency, warm/cold conditions, and representative workloads.
   Report edge-process peak RSS and p95 latency separately from whole-system
   peak memory and Ollama synthesis latency. The project targets edge-process
   RSS at or below 450 MB and p95 at or below 120 ms, but these are not verified
   results. Ollama is a separate, on-demand process; `keep_alive=60s` requests a
   model residency period and is not a measured total-system memory guarantee.
   Project accuracy targets (water mIoU 0.86, hard-negative mIoU 0.78, and
   boundary F1 0.82 at 3 px) and 95% frame-level coverage must be demonstrated
   with a reproducible report before the release is represented as meeting them.

## Privacy and deployment boundaries

Public datasets can still have license, consent, and redistribution conditions.
For restricted utility images, approve the training location and data flows
before uploading anything. Access controls, encryption, retention rules, and
incident handling protect infrastructure and raw files; a private cloud alone
is not a guarantee against model memorization.

Differentially private training can bound the change in the distribution of a
released model when one protected unit is added or removed, according to a
measured `(epsilon, delta)` privacy budget. An Opacus integration is a possible
future training option, not an implemented safeguard. Decide whether the unit is
an image, camera, person, or basin; record sampling, clipping, noise, accounting,
composition, and every private-data-dependent release. Image-level protection
does not automatically imply the same guarantee for an entire basin. DP is not
a promise that reconstruction is impossible, nor does it protect raw inputs,
logs, private calibration artifacts, or data processed outside the accounted
mechanism. Validate privacy and accuracy together before deployment.

Federated learning can avoid centrally pooling raw data, but shared updates can
still leak information. Secure aggregation, differential privacy, and protected
infrastructure address different threats and may be combined when justified;
none is a universal replacement for the others. The current repository does not
establish a federated or differentially private training implementation.

## References

- [W3C WAI: complex images](https://www.w3.org/WAI/tutorials/images/complex/) — short and long text alternatives for diagrams.
- [Conformal prediction beyond exchangeability](https://arxiv.org/abs/2202.13415) — assumptions and limitations under distribution shift.
- [Opacus FAQ](https://opacus.ai/docs/faq) — interpretation of differential privacy and its parameters.
- [NIST: privacy attacks in federated learning](https://www.nist.gov/blogs/cybersecurity-insights/privacy-attacks-federated-learning) — privacy risks from shared model updates.
- [ONNX Runtime: float16 and mixed precision](https://onnxruntime.ai/docs/performance/model-optimizations/float16.html) and [quantization](https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html) — distinct export approaches and compatibility considerations.
