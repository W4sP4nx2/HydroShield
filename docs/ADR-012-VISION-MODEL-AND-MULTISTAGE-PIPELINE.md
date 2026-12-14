# ADR-012: Vision model and multistage data pipeline

Status: accepted for the current exploratory research phase  
Decision date: 2026-12-03

## Decision

Keep **SegFormer-B0 as the first controlled supervised baseline**, but do not
promote or evaluate the externally produced partial CPU candidate. Rebuild the
experiment from the controlled, hash-bound manifest after the duplicate review
and run the ten-image CUDA overfit gate first. SAM 3, YOLO segmentation,
Mask2Former and any teacher-student method remain later, separately justified
comparisons. Dataset size is not a release gate: 10,000 images is neither
necessary for the first learnability test nor sufficient for target-utility
generalisation.

The model is an optional camera-context component. It is not the product's
water-quality trigger and cannot identify drinking-water contamination.

## LoRA decision · 9 December 2026

Use rank‑8 LoRA for the next reviewed CUDA experiment. Freeze the original
encoder weights, train the query/value adapters and binary decoder on paired
RGB frames and reviewed masks, and use calibration boundary F1 for checkpoint
selection. Record adapter and decoder tensors, the merged checkpoint, config,
input hashes and ONNX parity in the run dossier. Retain a separately named
rank‑0 full fine-tune comparison if the same reviewed split and evaluation
protocol are available. The current experiment still provides exploratory
learnability evidence. [Execution runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md#run-order)

## Demo exposure decision · 6 December 2026

Wait for target-site validation before displaying trained SegFormer output in
the demo. MaSTr1325 learnability, a locked research report and ONNX parity are
internal milestones. A model-enabled demo requires the separate authorized
site/camera/event holdout, agreed dry-frame and boundary-miss limits, a measured
runtime profile, and release approval for the exact artifact and scope. The
rule-based demo continues while these gates are open.
Model enhancement and integration spec (`outputs/HydroShield-model-enhancement-spec.md`)

## Evidence that changed the decision

The generated read-only receipt
`artifacts/reports/MODEL_CANDIDATE_AUDIT_2026-12-03_v4.json` audited
`~/Desktop/HydroShield-data` without modifying it. Generated
receipts are intentionally excluded from the Colab source package; the command
below can reproduce it against the external evidence root.

```bash
uv run hydroshield-model-candidate-audit \
  --external-root ~/Desktop/HydroShield-data \
  --output artifacts/reports/MODEL_CANDIDATE_AUDIT_<revision>.json
```

| Observation | Verified evidence | Consequence |
| --- | --- | --- |
| Candidate files exist | Candidate weights, configuration and external-data ONNX files have SHA-256 digests; ONNX structure has input `pixel_values` and output `logits` | Call it an **unverified partial CPU candidate**, not a trained HydroShield release |
| Candidate weights differ from the upstream local snapshot | Candidate and pretrained weight hashes differ | A weight change occurred; it does not prove correct training |
| Label contract is absent from the candidate config | No serialized `num_labels=2`, `id2label` or `label2id`; ignore index 255 is present | A consumer cannot verify that output channel 0 is background and channel 1 is water |
| Split identity is weak | 1,325 rows have only absolute image path, mask path and source; no hashes or camera/sequence/site/event groups | Exact path overlap is zero, but capture independence and content-level leakage are unproved |
| Paths are non-portable | All 1,325 split rows contain machine-specific absolute paths and a differently cased root spelling | The split cannot be reproduced unchanged on a case-sensitive Colab/Linux runtime |
| Run evidence is prose only | No machine-readable loss history, seed, environment lock, finite-gradient receipt, calibration, locked-test, ONNX parity or target-device benchmark receipt was found; no receipt binds the candidate to one reviewed training script | The narrative report cannot establish which code produced the files or authorize evaluation/deployment |

### Critical label error

MaSTr1325 defines obstacle/environment as 0, water as 1, sky as 2 and
uncertain boundaries as 4. The official dataset page also states that uncertain
edges are excluded from learning. The controlled mapping is therefore

\[
T(y)=
\begin{cases}
1 & y=1 \\
0 & y\in\{0,2\} \\
255 & y\in\{4,255\}.
\end{cases}
\]

Discovered external training loaders include the rule

\[
\tilde T(y)=\mathbb{1}[y>0],
\]

which turns sky and ignored boundaries into water. No machine-readable receipt
proves that the candidate avoided those loaders. The audit scanned all 1,325
masks and found 103,039,221 water pixels, 152,157,340 background/sky pixels and
5,309,039 ignore pixels. Water is 40.4% of valid pixels under `T`; `y>0` would
make 91.9% of all pixels positive and mislabel 136,296,260 pixels. Every mask is
affected. Discovered code also resizes masks without explicitly selecting
nearest-neighbour interpolation, creating another avoidable label risk. Because
the candidate is not bound to reviewed code, these findings require it to remain
on hold as evidence of water-segmentation quality; they do not prove which
script created it.

The label definitions are from the
[MaSTr1325 publisher](https://vicos.si/resources/mastr1325/).

## Why SegFormer-B0 remains the baseline

SegFormer combines a hierarchical Transformer encoder with a lightweight MLP
decoder and was designed as a semantic-segmentation family from B0 upward. That
matches the narrow question: can a compact fixed-class model learn reviewed
water/background boundaries? The architecture choice does not establish that
the data represent utility cameras. See the
[original SegFormer paper](https://arxiv.org/abs/2105.15203).

| Candidate | Appropriate HydroShield role | Decision now |
| --- | --- | --- |
| SegFormer-B0 | Compact supervised water/background baseline and later ONNX candidate | **Use after the controlled overfit gate** |
| SAM 3 | Promptable open-vocabulary annotation or teacher comparison; Meta describes text/exemplar segmentation and tracking | Hold until checkpoint terms, CUDA cost, prompt protocol, provenance and comparison endpoint are approved; do not replace the baseline |
| YOLO segmentation | Instance or object localisation when a later requirement needs tracked objects or bounded regions | Not required for one semantic water mask; add only after an ablation shows value |
| Mask2Former | Heavier semantic/instance/panoptic comparison for a justified multi-class study | Not justified by the current binary task or 8 GB edge objective |
| “COSMOS” | Unclear model identity and task contract | Do not adopt until an exact primary paper, repository, checkpoint, licence and endpoint are pinned |

Meta's official [SAM 3 project page](https://ai.meta.com/sam3/) and
[repository](https://github.com/facebookresearch/sam3) describe an open-vocabulary,
promptable image/video model and a CUDA-oriented reference environment. Those
capabilities may help annotation, but they are not evidence that SAM 3 is a
smaller or safer fixed-camera runtime.

## Dataset decision: coverage before count

The current 1,325 paired masks are sufficient to test wiring and supervised
learnability. They are not sufficient for a field claim because they are
maritime USV scenes, lack publisher camera/sequence identities, contain no
genuine dry set, have no environmental tags and contain no target utility.
The typed receipt
`artifacts/reports/MASTR1325_VISION_DATA_GAP_AUDIT_2026-12-03.json` binds the
EDA table and duplicate summary by SHA-256 and confirms that all 1,325 samples
contain more than 10% water, none has an environmental condition tag, and the
22 repeated similarity groups contain 63 samples. These are measured coverage
facts, not assumptions about model behavior.

The declared 10,000-image target is removed as a scientific gate. A larger
dataset may repeat the same camera geometry and worsen leakage. Admission is
source-specific:

| Source class | May train the camera baseline? | Reason |
| --- | ---: | --- |
| Reviewed MaSTr1325 image/mask pairs | Yes, exploratory only | Compatible pixel masks after correct remapping; wrong capture domain |
| Authorized fixed-camera utility images and masks | Yes, later controlled study | Required for target-site transfer and operational slices |
| Hu et al. four UK fixed camera sites | Reserve for a separate public research comparison | 559 verified water masks from one flood event. Whole-archive checksum and image provenance checks still precede inference. [Source audit](research/RESEARCH_SOURCES.md#four-uk-river-cameras) |
| FloodNet UAV imagery | Separate comparison only | The [FloodNet paper](https://arxiv.org/abs/2012.02951) describes post-Harvey high-resolution aerial imagery, not fixed-camera waterlines |
| NASA or Copernicus satellite rasters | No | Different sensor geometry, spatial unit, label meaning and research question; retain as contextual evidence |
| Clear Lake or Great Lakes measurement tables | No | Tabular/environmental observations are not paired camera masks |
| Laboratory results | Never as camera labels | Use only under an authorized water-quality contract with methods, units and interpretation |

Before expanding volume, collect the missing coverage cells: genuine no-water
frames; glare, shadow, rain, night, turbidity and occlusion; camera/site/event
groups; camera-geometry revisions; and an untouched authorized target-site
holdout. Every admitted item needs source terms, hash, label provenance and a
dependency group.

### Published camera reference · 11 December 2026

Evaluate the pinned NVIDIA ADE20K checkpoint as a local noncommercial
research reference on the audited Photi-LakeIce pairs. The input is one
fixed-camera RGB frame, and the target is the visible liquid-water mask on
its native pixel grid. Use the published 512 px image processor, resize
the 150 class logits to the native grid, and take the highest-scoring class.
Before scoring, fix the open-water mapping to water (21), sea (26), river
(60) and lake (128). Use the published weights and this fixed mapping
throughout the comparison. [Pinned configuration](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512/blob/489d5cd81a0b59fab9b7ea758d3548ebe99677da/config.json)

Compare pooled water IoU and recall, and false water on dry frames and
pixels, on the same scored masks as the four fixed rules. Report camera
and winter counts. This is a frozen reference comparison on correlated
frames at one lake. Checkpoint training-image overlap is unresolved.
The reviewed MaSTr1325 experiment and the authorized intake study retain
their own evaluation gates. [NVIDIA model license](https://github.com/NVlabs/SegFormer/blob/master/LICENSE) ·
[Photi-LakeIce source and citations](https://github.com/prs-eth/photi-lakeice-dataset)

#### Published ONNX reference

Export the same pinned checkpoint through the project's fixed-shape ONNX
wrapper. Retain all 150 ADE20K logits and the encoder embedding. The compact
variant stores selected initializers in FP16 and reconstructs them for FP32
computation. Keep the model, exact reference receipt, and license bound by SHA-256.

Before inference, select the first sorted water-present and dry pair from
each scored camera/winter group. Compare the two ONNX graphs with PyTorch on
those six frames. Record finite outputs, tensor differences, and water-mask
disagreement at native resolution. The probe uses FP32 tolerances of
`atol=1e-4` and `rtol=1e-3`. The compact logit diagnostic uses a 0.1
absolute tolerance. Both probes cap native mask disagreement at 0.1%.
Use these reference results to debug the export path. The binary training
pipeline keeps its own calibrated mask, tolerances, held-out evaluation,
and release rules.

Replay the compact graph on the complete frozen Photi cohort. Require support
and fixed-rule counts to match the PyTorch reference receipt. Report changes
in water IoU, recall, dry-frame frequency, and false water area. On-device
timings describe single-image graph execution with the measured model shape
and thread count. They exclude image preparation and native-grid mapping.
[Reference walkthrough](research/RESEARCH_SOURCES.md#published-onnx-runtime-reference)

#### Freshwater reference

Apply the same published checkpoint, image processor and four-class water
mapping to both audited ROSEBUD traversals. Score the PyTorch checkpoint, its
previously exported FP32 and FP16-weight ONNX graphs, and the four fixed mask
rules on all 549 paired 512 × 384 class-ID masks. Compare pooled water IoU,
recall and mean Boundary F1 at three pixels by traversal. Check each ONNX
mask against the PyTorch mask with the existing 0.1% per-frame disagreement
limit. Keep the checkpoint, mapping, cohort and comparison rules fixed.

The unit is one moving-camera image. The outcome is a visible water mask
on the dataset pixel grid. Two correlated traversals can show local
segmentation behaviour and ONNX agreement. An authorized intake evaluation
needs fixed cameras, dry scenes, independent capture groups and separate
waterline geometry and outcome records. The supervised MaSTr experiment
retains its own review, training, calibration and locked scoring gates.
[Freshwater dataset and benchmark](research/RESEARCH_SOURCES.md#rosebud-freshwater-camera-comparison)

### MODD2 water-edge benchmark decision

Reserve MODD2 for a moving-camera water-edge comparison after the trained
MaSTr1325 checkpoint and its calibration are frozen. Its rectified left frames
pair with an edge annotation and obstacle boxes. Compare column-wise boundary
error across recording groups. The benchmark shares the Gulf of Koper with
MaSTr1325. Whole recording groups and a cross-dataset overlap audit are required
before any sequence-transfer claim. A geographically independent trial needs
a separate site. Confirm the data terms before admitting assets.

Keep MODD2 frames and derivatives out of fitting, augmentation, threshold
selection and calibration. The published MaSTr1325 experiment adapted
training colors using seven MODD2 images. Its tables describe that experiment.
[MaSTr1325 paper, §V-B](https://data.vicos.si/publications/bovcon2019the.pdf#page=4).
[Source inventory](research/RESEARCH_SOURCES.md#modd2-rectified-camera-inventory) ·
[Pilot and decision criteria](thesis_ops/HYDROSHIELD_WATER_WORKFLOW_PILOT.md#modd2-camera-waterline-pilot).

### External fixed-camera comparison

Use the Hu et al. archive for fixed-camera transfer outside the Gulf of
Koper. Hold all four UK cameras out of fitting and keep their common 2012
flood visible. Score 12 catalogue-selected frames per camera against the
published masks. Compare the existing published SegFormer ONNX graph with
the fixed water-mask rules using water IoU, Boundary F1 and penalized
column-wise waterline error. The unit for geographic reporting is the
entire camera site. A release needs an authorized target camera, additional
events and reviewed dry scenes.
[Four-camera source and labels](research/RESEARCH_SOURCES.md#four-uk-river-cameras).

## Required analytics and mathematical gates

| Gate | Required calculation | Why it matters |
| --- | --- | --- |
| Label audit | Raw label histogram, `T(y)` mapping receipt, ignore-pixel count and overlay sample | Prevents sky/ignore pixels becoming water |
| Leakage | \(L=\sum_g \mathbb{1}(|S_g|>1)=0\) for camera/sequence/site/event and duplicate groups | Stops background and near-sequence memorisation |
| Trivial baselines | All-background, all-water and simple horizon/colour baselines on the same groups | Shows whether the network beats dataset prevalence |
| Segmentation | Per-image water IoU, Dice, precision, recall and macro summaries | Prevents large masks dominating an aggregate score |
| Boundary | Boundary F1 within the pre-registered three-pixel tolerance | Measures the stated waterline task |
| Hard negatives | False-positive water area per genuine dry frame | Measures the current largest blind spot |
| Slices | Counts and metrics by site, camera, event, glare, rain, night, shadow and water fraction | Exposes hidden subgroup failures and empty slices |
| Calibration | Reliability/Brier evidence plus risk-coverage under abstention | Makes uncertainty and review load explicit |
| Transfer | Untouched-site and leave-one-camera/sequence/event-out results | Separates learnability from field transfer |
| Runtime | ONNX/reference parity, p50/p95 latency, peak RSS, swap and failure rate on the named device | Tests the deployment profile rather than assuming it |

The ten-image overfit gate uses ten distinct accepted dependency groups and
requires finite gradients plus water IoU at least 0.95 on those same ten images.
Passing it proves that the implementation can memorize a tiny checked sample;
it does not prove generalisation.

## Efficient multistage architecture

1. **Authority and source router:** keep camera, satellite, telemetry,
   laboratory and policy evidence in distinct contracts.
2. **Immutable intake:** hash source bytes, record terms and quarantine failed
   records.
3. **Semantic normalization:** apply source-specific label/unit mappings and
   preserve ignore/missing states.
4. **Coverage and dependency analysis:** report slice coverage, duplicates and
   group identities before splitting.
5. **Smallest baseline:** compare trivial baselines, then the controlled
   SegFormer-B0 experiment if justified.
6. **Evaluation and abstention:** frozen grouped evaluation, uncertainty and
   hard-negative review; no test-driven retraining.
7. **Artifact gate:** export the research candidate after checkpoint selection
   and bind the export to the checkpoint dossier before the locked test.
   Bind the completed test report to that dossier.
8. **Target runtime gate:** measure ONNX parity and the selected deployment
   profile before human promotion.
9. **Read-only evidence service:** FastAPI assembles exact-scope references;
   it does not run training or control utility equipment.

The inference notebook and FastAPI share the ONNX image path. The frame
score is the mean of the highest-scoring pixel decile. A frozen conformal
calibration provides a prediction set, with an abstention when the set has
zero or two labels. Grouped checkpoint metrics carry their own denominator
and lineage. The release validator accepts the optional metrics artifact
when its ONNX digest and threshold match the signed model and calibration.
Compare the checkpoint and service outputs at mask level during parity
testing before approving a release. A derived FP16-weight graph may meet
the 8 MB file budget while retaining FP32 activations, input and outputs.
It must independently pass the same checkpoint and restored mask comparisons
before the test reservation. Hold-out scoring records metrics per frozen
ONNX digest at the original image resolution. Measure the selected variant on
the named target before release review.
[ONNX Cast specification](https://onnx.ai/onnx/operators/onnx__Cast) ·
[ONNX Runtime graph optimizations](https://onnxruntime.ai/docs/performance/graph-optimizations).

Unsloth Studio documents local language and vision-language workflows, Data
Recipes, and safetensors or GGUF export. Use a separate synthetic formatting
evaluation if considering its local OpenAI-compatible endpoint. Studio's
published examples leave SegFormer semantic masks and ONNX deployment
unverified, so the controlled Colab and ONNX Runtime path remains the camera
pipeline. [Unsloth Studio manual](https://unsloth.ai/docs/new/studio).

Caching is valid only when its key includes source digest, preprocessing/code
revision, model revision and scope. A cache hit must never cross basin,
jurisdiction, utility or policy revision.

## RAG, agents and provider routing

- The canonical RAG path is exact-scope policy retrieval with deterministic
  jurisdiction, basin and effective-date filters before vector ranking. Qdrant
  may run locally and persist to disk, as supported by the
  [official Python client](https://github.com/qdrant/qdrant-client). It does not
  supply segmentation labels or authorize actions.
- Direct typed Python and FastAPI remain canonical. LangChain and LangGraph are
  optional adapters for the fixed review graph, not business logic.
- Review agents receive aggregate receipts only. A deterministic reducer can
  hold; a model critic can add `HOLD` or `ESCALATE` but cannot approve training,
  publication or utility action.
- OpenRouter is a provider gateway, not an intelligence or safety layer. Model,
  provider, retention policy, region, price, token count, latency and output
  validation must be recorded per call. OpenRouter's own documentation notes
  provider selection and zero-data-retention controls; provider practices still
  vary. No raw utility, laboratory or personally identifying records may be
  routed there without separate written authorization. See the
  [official routing controls](https://github.com/OpenRouterTeam/docs/blob/main/guides/routing/provider-selection.mdx)
  and [privacy policy](https://openrouter.ai/privacy/).

PostgreSQL is not required to prove the present local research contract. Adopt
it only when an authorized multi-user pilot requires durable identity,
concurrency, backup and migration evidence. The existing local append-only
audit and scoped Qdrant path remain the bounded thesis implementation.

## Ordered next actions

1. Complete the hash-bound [human duplicate-review gate](MASTR1325_DUPLICATE_REVIEW_GATE.md)
   for all 22 groups and archive its typed receipt. This is an accountable
   attestation, not a cryptographic signature or proof of capture independence.
2. Regenerate one portable manifest with relative paths, SHA-256 values,
   accepted dependency groups, frozen roles and the correct label mapping.
3. Verify the three Colab input hashes in the live CUDA runtime.
4. Run smoke, then the ten-image overfit gate; stop on any non-finite gradient,
   label mismatch or IoU below 0.95.
5. Only after that gate, train the 1,065-row controlled exploratory split and
   report per-image, boundary, slice, calibration and runtime evidence.
6. Defer SAM 3, YOLO, Mask2Former, distillation and dataset unions until the
   baseline identifies a deficiency they can test. An opt-in OpenRouter smoke
   command can verify account connectivity with one fixed synthetic fixture.
   It runs independently of training, FastAPI and retrieval. See the
   [smoke command](DATA_MODEL_SERVICE_READINESS.md#scoped-retrieval-caching-and-openrouter).

