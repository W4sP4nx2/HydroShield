# Notebook map

HydroShield has **one uploadable GPU training notebook**:

- [`hydroshield_colab_gpu_segmentation.ipynb`](hydroshield_colab_gpu_segmentation.ipynb)
  is the canonical Colab NVIDIA workflow for the authorized MaSTr1325 →
  SegFormer experiment. It calls tested Python modules; it does not contain a
  second implementation of preprocessing, training, metrics or export.
  The selected workflow uses `LORA_RANK = 8` and
  `RUN_NAME = 'mastr1325-segformer-b0-lora8-exploratory-v1'`. It fine-tunes
  the attention adapters and binary decoder on reviewed pixel masks. All
  execution switches start off and the notebook preserves the bound config. [Accelerator and LoRA runbook](../COLAB_GPU_SEGMENTATION_RUNBOOK.md#cuda-native-tpu-and-lora)

The other top-level notebooks support local inspection and experiments.

| Notebook | Purpose | GPU training authority |
| --- | --- | --- |
| [`hydroshield_evidence_formatter.ipynb`](hydroshield_evidence_formatter.ipynb) | Opens the saved public observation formatter results and optionally calls the Python training module | Local formatter only |
| [`hydroshield_onnx_inference.ipynb`](hydroshield_onnx_inference.ipynb) | Displays ONNX water masks, frame scores, quality holds and linked grouped test metrics | None |
| [`hydroshield_data_engineering_math.ipynb`](hydroshield_data_engineering_math.ipynb) | Executes synthetic fixtures for the thesis equations and data gates | None |
| [`hydroshield_staged_water_risk_mvp.ipynb`](hydroshield_staged_water_risk_mvp.ipynb) | Demonstrates the read-only product/evidence boundary | None |
| [`hydroshield_water_quality_mvp.ipynb`](hydroshield_water_quality_mvp.ipynb) | Reviews the small tabular potability proxy on CPU | None; its rows cannot train image segmentation |
| [`hydroshield_pretraining_multi_agent.ipynb`](hydroshield_pretraining_multi_agent.ipynb) | Demonstrates a read-only governance review with synthetic fixtures | None; it cannot authorize or start training |
| [`hydroshield_kaggle_mvp.ipynb`](hydroshield_kaggle_mvp.ipynb) | Older Kaggle orchestration reference | Not canonical; do not upload for the current run |

The [`archive/`](archive/) folder contains framework or model experiments that
are outside the active path. Do not upload those notebooks to Colab.

## Run the inference notebook

Open [the inference notebook](hydroshield_onnx_inference.ipynb) with a local
Python 3.12 kernel using the HydroShield environment (install `ipykernel` in
that environment if needed). Run all cells with `RUN_DIR = None` to use a
generated example, or set `RUN_DIR` to the approved research run's `train`
directory and `FRAME_PATH` to a permitted local frame. Keep notebook outputs
with real images in approved storage.

With `RUN_DIR = None`, choose `SYNTHETIC_FRAME = "overexposed"` to reproduce
the camera quality hold. The notebook prints the reason and the selected ONNX
digest. The frame score, mask and prediction set stay unavailable. When a
research artifact has a matching locked report, its grouped test metrics
remain available during a frame hold.

The executed synthetic example is in HydroShield-data at
`data/reports/vision_notebook/hydroshield_onnx_inference.synthetic.ipynb`.

See the [camera readiness guide](../DATA_MODEL_SERVICE_READINESS.md#optional-camera-branch)
for the aggregate metrics artifact and API.

## Why AutoLabeler does not need a second HydroShield notebook

AutoLabeler produces one suggested class per image. SegFormer requires one
reviewed class value per pixel. Therefore the two logical pipelines connect
only after a person creates or verifies a mask:

```text
unlabelled images
  -> optional AutoLabeler triage CSV
  -> human annotation/review
  -> reviewed image + mask + provenance + dependency group
  -> manifest.csv
  -> canonical GPU segmentation notebook
```

`hydroshield.autolabeler_review` converts an upstream CSV into a hash-bound,
quarantined review queue. Every row has a blank `mask_path`, `split=excluded`
and `training_eligible=false`. The existing manifest builder and audit are the
only bridge into training after reviewed masks and real grouping metadata
exist. A class CSV never plugs directly into the trainer.

