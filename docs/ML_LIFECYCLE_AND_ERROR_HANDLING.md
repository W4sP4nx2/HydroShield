# ML lifecycle and fail-closed error handling

**14 December 2026.** The [current MVP](MVP_ARCHITECTURE.md) demonstrates two synthetic cases. The [satellite candidate](SATELLITE_EVALUATION.md) failed its comparison. [Camera training](MASTR1325_DUPLICATE_REVIEW_GATE.md) needs human duplicate review. The gates below apply independently to each proposed release.

Status date: 2026-11-27  
Scope: the authorized MaSTr1325-to-SegFormer exploratory vision run and the
later local HydroShield service

## Decision

HydroShield treats machine learning as a controlled loop, not as a notebook
that ends when training finishes. Every transition requires a versioned input,
a measurable gate and a machine-readable receipt. A failed gate stops the run;
it does not lower a threshold, change a split or silently substitute data.

This operationalizes the lifecycle described by Varshney—problem
specification, data understanding, preparation, modeling, evaluation,
deployment and monitoring—and Google's advice to make the first pipeline
simple, test infrastructure separately and measure training-serving skew. It
also limits the data, configuration and undeclared-consumer debt described by
Sculley et al. Sources and scope limits appear at the end of this guide.

## Lifecycle diagram

```mermaid
flowchart LR
    accTitle: HydroShield machine-learning lifecycle with fail-closed gates
    accDescr: A scoped thesis question and authorized versioned data pass data and leakage gates before a simple baseline. A ten-image learnability gate permits baseline training. Calibration curves guide a separate tuning loop while the test role stays closed. A locked candidate then passes export, parity, resource, security and human approval gates before read-only shadow use. Monitoring may open a new versioned cycle but cannot mutate the deployed model.

    S["Scope, claim ceiling and owner"] --> D["Authorized data revision"]
    D --> Q{"Schema, quality, labels and leakage pass?"}
    Q -->|No| HOLD["Stop + failure_report.json"]
    Q -->|Yes| B["Simple frozen baseline"]
    B --> O{"10-image overfit gate passes?"}
    O -->|No| HOLD
    O -->|Yes| T["Baseline training"]
    T --> C["Calibration curves and slices"]
    C --> H{"One declared tuning change improves calibration?"}
    H -->|No| HOLD
    H -->|Yes| T
    C --> L["Lock code, data, config and checkpoint"]
    L --> E["One final test-role evaluation"]
    E --> R{"Export, parity, Mac RSS/latency and release pass?"}
    R -->|No| HOLD
    R -->|Yes| SH["Read-only shadow service"]
    SH --> M["Input, prediction, outcome, latency and security monitoring"]
    M -->|Threshold breach| S
```

### Structured description

1. A named product question, claim ceiling and responsible owner bind the run.
2. Dataset, license, source revision, manifest, code, configuration and model
   revision are immutable run inputs.
3. Schema, checksum, image/mask, sensor-quality and group-leakage failures stop
   before training and write a bounded failure receipt.
4. The first model is a simple reproducible transfer-learning baseline. The
   ten-image gate proves only that tensors, labels, loss and gradients can learn
   known pairs.
5. Baseline training produces per-epoch training loss and calibration metrics.
   Hyperparameters are selected outside training, one declared search run at a
   time. The test role is not used for tuning.
6. After configuration lock, one final test-role evaluation may be recorded.
   The current MaSTr split is not capture-independent, so even that result is
   exploratory rather than a generalization claim.
7. A candidate cannot enter the local service until ONNX parity, fixed Mac
   latency/RSS, security and human release gates pass. The first field mode is
   read-only shadow operation, not automatic control.
8. Monitoring may start a new versioned cycle. It cannot silently retrain or
   overwrite the deployed artifact.

## Current lifecycle evidence

| Stage | Required evidence | Evidence now | Transition rule |
| --- | --- | --- | --- |
| Scope | Thesis question, harm boundary, metrics and claim ceiling | Product and experiment scope are documented | Do not optimize an undefined product outcome |
| Data authority | License, source revision, manifest, hashes and run approval | MaSTr1325 receipt and authorization are present | Exact hashes must match in the GPU runtime |
| Data preparation | Pair audit, split roles, image-quality checks and visual overlays | 1,325 pairs audited; nine overlays; no degraded frames | Any corrupt pair, unknown label or group overlap stops |
| Smoke | Shared preprocessing, binary labels and finite tensor shapes | Passed on ten real pairs | Shape evidence makes no quality claim |
| Ten-image overfit | Water IoU at least 0.95 and finite non-zero gradients | - | Full training remains blocked |
| Baseline training | Fixed configuration, train/calibration curves and checkpoint lineage | - | Tune only after the baseline report exists |
| Final evaluation | Locked candidate and untouched test-role receipt | - | Evaluate once; do not tune on it |
| Export and edge | PyTorch/ONNX parity, Mac latency, RSS and failure behavior | - | No model promotion |
| Service and monitoring | Signed release, shadow protocol, rollback and drift/outcome rules | - | Health-only service remains fail-closed |

## Training and tuning contract

### What is fixed before each run

- dataset and manifest SHA-256;
- checkpoint and pinned revision;
- seed, image size, batch size and epoch budget;
- encoder and decoder learning rates;
- weight decay, augmentation probabilities and gradient accumulation;
- calibration metric, slice definitions and stopping rule;
- code/package hash and authorization receipt.

Weights and biases are learned parameters. The values above are
hyperparameters or governance inputs. Changing any of them creates a new run
identity; resuming with a different settings fingerprint is rejected.

### Outer tuning loop

1. Run the fixed baseline.
2. Compare training loss with calibration water IoU, boundary F1, waterline
   error and dry-scene false positives by epoch and condition slice.
3. Change one declared family of hyperparameters or one architecture decision.
4. Retrain from a clean run identity and compare on the same calibration
   protocol.
5. Select and lock the candidate without reading the test-role score.
6. Evaluate the locked candidate once on the test role.

Grid, random or Bayesian search is not part of the current MVP. A search tool
is justified only after the baseline, independent groups and a compute budget
exist. The current exploratory MaSTr split is a similarity guard, not an
independent test; tuning cannot repair that evidence limitation.

### Overfitting and underfitting decisions

| Observation | Diagnosis to investigate | Permitted next experiment |
| --- | --- | --- |
| Training improves while calibration degrades | Overfitting or split mismatch | More representative grouped data; stronger weight decay; milder architecture; reviewed augmentation; early stopping |
| Training and calibration both remain poor | Underfitting, wrong labels/loss, frozen backbone or insufficient optimization | Inspect overlays/labels and gradients first; then learning rate, epoch budget or model capacity |
| Mean IoU improves but boundary F1/waterline error does not | Objective/metric mismatch | Retain decision-relevant metrics; test boundary loss only as a declared ablation |
| Overall score improves but glare/dry-scene slice worsens | Hidden subgroup failure | Hold promotion; add reviewed hard negatives and report slice coverage |
| Test role drives a configuration change | Test leakage | Discard the selection claim, create a new untouched evaluation set and rerun the protocol |

The active baseline uses AdamW weight decay, train-only controlled augmentation
and calibration Boundary-F1 early stopping (`patience=4`, `min_delta=0.001`).
The best calibration epoch is restored before the candidate is saved; the
selection state is checkpointed for safe resume. The pretrained SegFormer
architecture contains its own dropout configuration, so HydroShield does not
add an undocumented dropout layer. Automated hyperparameter search is **not
implemented**; the 20-epoch value is a maximum baseline budget, not a promise
that every run consumes all epochs.

## Error-handling contract

| Failure point | Detection | Required response | Retry condition |
| --- | --- | --- | --- |
| Authority or hash mismatch | Receipt validation before gradients | Abort; preserve expected and observed hashes | Correct, approved immutable inputs |
| Corrupt/degraded frame | Decode, variance and blown-white checks | Quarantine with reason; never invent a label | Reviewed replacement or documented exclusion |
| Image/mask mismatch | Pair, shape, checksum and label-domain audit | Abort the affected manifest revision | Rebuilt audited manifest |
| Split leakage | Duplicate and group intersection audit | Abort all reported scores | New frozen split with zero overlap |
| Preprocessing skew | Shared NumPy/OpenCV code, tensor invariants and reverse overlay | Abort export/service promotion | Shared-code and parity tests pass |
| CUDA OOM | Runtime exception plus run/config hashes | Stop; do not silently resize images | New run with declared batch/accumulation change |
| NaN/Inf loss or zero/non-finite gradient | Per-step gradient inspection | Abort immediately | Root cause fixed; new run identity |
| Library/model layout drift | Pinned revision and module-contract test | Abort; add a narrow compatibility test | Local tests and live smoke/overfit rerun |
| Calibration regression | Per-epoch curves and frozen slice metrics | Hold candidate | Declared retraining experiment |
| Export mismatch | Same tensor through PyTorch and ONNX | Block promotion | Parity report passes measured tolerance |
| Mac memory/latency breach | Fixed device benchmark | Block promotion | Smaller or optimized candidate is re-evaluated |
| Missing SOP/citation or ambiguous vision | Evidence/conformal gate | Human review; LLM remains asleep | Exact-scope evidence and gate pass |
| Drift or target outcome degradation | Versioned monitoring window | Alert, investigate and open a new governed cycle | New candidate passes every release gate |

The training CLI now writes `failure_report.json` on uncaught runtime failures
when `--output-dir` is available. It records the failure type/message and hashes
of the manifest and configuration, then re-raises the original exception. It
does not convert failure into success or include secrets and raw frames.

## Deployment policy for the MVP

The lifecycle literature describes shadow, canary and champion/challenger
rollouts. HydroShield uses only **read-only shadow mode** for its first target
study. Canary or automatic champion replacement is premature because no target
utility baseline, release artifact, device benchmark or operator outcome study
exists. A later registry must bind model weights to the exact run, dataset,
code, environment, metrics and approval. Ollama/RAG formatting is downstream
of deterministic evidence gates and is not part of model training.

## References and how they are used

1. Martin Zinkevich, [*Rules of Machine Learning*](https://developers.google.com/machine-learning/guides/rules-of-ml), Google. Used for the simple-first-pipeline rule, infrastructure tests, train/serve consistency, freshness and silent-failure monitoring. It does not define HydroShield thresholds.
2. D. Sculley et al., [*Machine Learning: The High-Interest Credit Card of Technical Debt*](https://research.google.com/pubs/archive/43146.pdf), 2014. Used to justify explicit data/config dependencies, narrow boundaries, lineage and consumer declarations. It is a systems-risk paper, not evidence that HydroShield works.
3. Kush R. Varshney, [*Trustworthy Machine Learning, Chapter 2: Machine Learning Lifecycle*](https://www.trustworthymachinelearning.com/trustworthymachinelearning-02.pdf). Used for the end-to-end problem/data/model/evaluation/deployment/monitoring frame and governance from the beginning.
4. MLflow, [*ML Lifecycle Management Explained for Engineers*](https://mlflow.org/articles/ml-lifecycle-management-explained-for-engineers/) and [Model Registry documentation](https://www.mlflow.org/docs/latest/registry/). Practitioner guidance used for lifecycle terminology, lineage, progressive release and rollback design; it is not a peer-reviewed source or a current project dependency.
5. [*The Machine Learning Complete Handbook*](https://engr-rabbi.github.io/ml-handbook/). A supplementary learning map for preprocessing, supervised/unsupervised learning, evaluation and tuning. It does not authorize a method or establish project performance.

The supplied ResearchGate lifecycle guide and commercial lifecycle blog remain
background reading until their claims and bibliographic details are verified.
Search-result pages, LinkedIn posts, Scribd documents and Reddit discussions are
not thesis authorities.

### Source-to-control traceability

| Curated source idea | HydroShield control | Evidence produced |
| --- | --- | --- |
| Google: make the first pipeline simple and test infrastructure separately | One SegFormer baseline, shared preprocessing, smoke and ten-image overfit before full training | `smoke_report.json`, overfit `training_report.json`, unit/failure tests |
| Google: prevent training-serving skew | The same NumPy/OpenCV preprocessing module feeds training and ONNX inference | tensor invariants, reverse overlay and later ONNX parity receipt |
| Sculley et al.: data/configuration debt and undeclared consumers create hidden coupling | Immutable manifest/config hashes, narrow AutoLabeler handoff and no notebook implementation fork | checkpoint lineage, failure receipt and excluded triage contract |
| Varshney: governance belongs across the lifecycle | Authority, claim ceiling, grouped evaluation and human release are gates, not end notes | authorization, audit and release receipts |
| MLflow practitioner guidance: link models to runs/data/config and use recoverable releases | Checkpoint/run identity plus read-only shadow as the first service mode | candidate report, registry-ready lineage and rollback boundary |
| Supplementary handbook: preprocessing, EDA, evaluation and tuning are distinct stages | Data audit and EDA precede a fixed baseline; tuning is an outer loop and the test role stays sealed | readiness report, curves, early-stopping state and one locked test receipt |

These sources justify engineering controls, not performance claims. A passed
control proves that a transition was executed as specified; it does not prove
target-utility accuracy, safety or climate impact.
