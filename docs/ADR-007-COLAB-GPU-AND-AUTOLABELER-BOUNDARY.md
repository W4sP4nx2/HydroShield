# ADR-007: Colab GPU training and AutoLabeler boundary

Status: accepted design; thesis-only exploratory run authorized, gradients not run  
Date: 2026-11-27  
Supersedes: the accelerator choice in ADR-001 for the active public vision
experiment; the local-source-of-truth and notebook rules remain unchanged.

## Context

The repository has tested preprocessing, manifest, split-leakage, segmentation
loss, metric and export components. A permitted MaSTr1325 bundle, real manifest
and external noncommercial thesis authorization now exist outside Git. The
revision-bound image EDA gate passes, but the ten-image overfit, full training,
ONNX parity and service gates have not run. The checked-in water-potability,
cyber-security and water/air-quality tables do not contain pixel masks and
cannot train the vision model.

[AutoLabeler](https://github.com/caiochf/autolabeler) is a few-shot whole-image
classifier. Its documented fallback can still select a class when a vote gate
fails. Classification output cannot provide the pixel boundaries required by
the HydroShield segmentation objective. The repository page reviewed for this
decision did not expose an explicit license file, so its code is not vendored.

## Decision

1. The canonical zero-cost accelerator is a Google Colab NVIDIA GPU using
   [the Colab segmentation notebook](notebooks/hydroshield_colab_gpu_segmentation.ipynb).
   Kaggle remains an alternate runtime. TPU, QLoRA and TensorFlow notebooks are
   archived experiments, not active paths.
2. The notebook contains orchestration only. Shared preprocessing, the
   cross-entropy plus Dice objective, evaluation, checkpointing and export stay
   under `src/hydroshield/`.
3. Project code and data are separate ZIP inputs. Colab extracts them to
   ephemeral `/content`; only reports, checkpoints and candidates return to
   Drive.
4. Training switches remain off until an external `RUN_AUTHORIZATION.json`
   names the dataset release and license, exact checkpoint revision, intended
   use, approver and date.
5. A full run requires disjoint train, calibration and untouched test groups.
   The manifest audit fails on group leakage, missing files, checksum drift,
   unknown mask values and exact or configured near-duplicate leakage.
6. Warm training requires a passed ten-image overfit report from the same
   manifest. Checkpoints are bound to the manifest, base checkpoint and
   training settings. A mismatched resume fails.
7. AutoLabeler output may only prioritize whole images for human review through
   `hydroshield.autolabeler_review`. Fallback rows fail closed. Every output
   keeps a blank `mask_path`, `split=excluded`, `quality_status=quarantined`,
   `training_eligible=false` and unverified provenance. Its receipt binds the
   source and triage CSV hashes. It cannot authorize training or generate
   segmentation ground truth.

## Mathematical contract

For valid pixels \(V\), the active objective is stable two-class
cross-entropy plus soft Dice:

\[
L=-\frac{1}{|V|}\sum_{i\in V}\log p_i(y_i)
+1-\frac{2\sum_{i\in V}p_i y_i+\epsilon}
{\sum_{i\in V}p_i+\sum_{i\in V}y_i+\epsilon}.
\]

Mask value 255 is absent from both denominators. The ten-image gate requires
finite, non-zero gradients and water IoU at least 0.95 on the same ten images.
That is a learnability check, not generalization evidence. Model selection uses
the calibration split; one final grouped test evaluation remains untouched
until training ends.

## Consequences

- Colab availability does not resolve data rights, checkpoint rights,
  pretraining overlap or missing dependency groups.
- MaSTr1325 is a candidate public research source because the
  [publisher](https://data.vicos.si/borja/viamaro/index.html) provides
  pixel-wise masks and lists CC BY 4.0. Its local archive revision and capture
  groups still need to be recorded; absent groups must not be invented.
- The proposed NVIDIA ADE20K checkpoint remains blocked by the terms and
  overlap questions in ADR-006. The notebook is runnable infrastructure, not
  authorization to download or fine-tune those weights.
- No Colab result is promoted until ONNX parity, fixed Mac latency/RSS,
  release-bundle and human-review gates pass.

## Rejected alternatives

| Alternative | Reason |
| --- | --- |
| Treat AutoLabeler classes as masks | A class label has no water boundary and would corrupt pixel supervision. |
| Random row split when groups are unknown | Adjacent or same-scene frames can leak across evaluation roles. |
| Train from the current tabular bundle | Its rows measure water chemistry or cyber/air-quality attributes, not image pixels and masks. |
| Put training code in the notebook | Hidden notebook state would split the implementation from unit tests and the edge preprocessing contract. |
| Start warm training without the overfit gate | It spends accelerator time before proving the loss, labels and gradients can learn ten known pairs. |

