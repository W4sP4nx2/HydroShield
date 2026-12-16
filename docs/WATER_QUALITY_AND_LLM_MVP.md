# Water-quality data readiness and local LLM lifecycle

## What HydroShield is solving

HydroShield turns separate, reviewable observations into evidence for a duty
operator. Images locate visible water. Tabular measurements rank samples for
qualified review. Scoped SOP retrieval supplies current authorized guidance. A
small local language model may format that verified evidence, but it cannot
invent a reading, threshold, citation, or control action.

The architecture is intentionally not a single “water foundation model.” A city
pollution index, an industrial-control question, a lake chlorophyll measurement,
a binary potability proxy, and a shoreline mask do not share the same label or
release evidence.

## Data decision

Only Kaggle Water Potability enters the current supervised tabular baseline. It
contains 3,276 rows and 1,278 positive proxy labels (39.01%). The source has no
sample timestamps, facilities, site groups, units in the file, laboratory
methods, detection limits, or label-adjudication record. Its five folds are
therefore row-stratified diagnostics, not geographic evidence.

The strongest current CPU baseline is histogram gradient boosting:

| Metric | Measured value |
| --- | ---: |
| Average precision | 0.5831 |
| ROC AUC | 0.6629 |
| Balanced accuracy | 0.6074 |
| Sensitivity at 0.5 | 0.3435 |
| Specificity at 0.5 | 0.8714 |
| F1 at 0.5 | 0.4448 |
| Brier score | 0.2161 |
| Ten-bin ECE | 0.0388 |

These numbers do not justify fine-tuning a tabular foundation model or deploying
a potability decision. Next data must add real group identity, time, units,
methods, and target provenance. The first release experiment should be a
facility-grouped or leave-one-site-out comparison against the existing dummy,
logistic, and histogram-boosting baselines.

## Why every requested dataset is not needed

- NASA Clear Lake and Great Lakes measurements are useful future environmental
  representation or shift data, after an official revision is pinned. They are
  not drinking-water labels.
- NASA coastal ancillary data is geography rather than sample chemistry and is
  excluded until its license and incremental value are approved.
- Water and Air Quality contains city indices and WHO air particulate data. It
  does not enter the drinking-water table.
- OT-ICS is a different security mission and is excluded from both the water
  model and the current formatter.
- Brisbane can become auxiliary time-series data only after its provenance,
  units, stations, and outcome mapping are recorded.
- BATADAL remains a separate defensive telemetry anomaly track.

## LLM stages

### Stage 1: open behavior data

Skip by default. Use only a reviewed dataset whose examples match the exact
operator-card schema, citations, allowed actions, refusals, and tone. Compare
base + RAG with Stage-1-adapter + RAG on untouched cases. The 500–1,000-example
claim is handled as a learning curve at 100, 250, 500, and 1,000 examples, not a
promise.

### Stage 2: authorized customer behavior data

Require written authorization, an approved GPU environment, redaction and
retention rules, and case-grouped train/evaluation splits. Fine-tune behavior;
keep customer SOP text and changing facts in scoped RAG. Save the adapter as
`adapter_model.safetensors`.

### Stage 3: merge and convert

If Stage 1 earns promotion, safe-merge it into an immutable base before training
the Stage 2 adapter. Merge the final promoted adapter into 16-bit safetensors,
convert with llama.cpp `convert_hf_to_gguf.py`, and quantize first to `Q4_K_M`.
Verify the GGUF against the same held-out behavior suite.

### Stage 4: serve

Ollama is the serving layer only. The `Modelfile` points to the local GGUF,
preserves the reviewed chat template, pins `num_ctx=2048` and temperature zero,
and the application uses `keep_alive=60s`. The edge RAG service calls
`http://localhost:11434` only after conformal, scope, retrieval, citation, and
allowed-action checks.

Official implementation references: [TRL SFTTrainer](https://huggingface.co/docs/trl/sft_trainer),
[PEFT checkpoint merging](https://huggingface.co/docs/peft/developer_guides/checkpoint),
[llama.cpp quantization](https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md),
[Ollama Modelfile](https://docs.ollama.com/modelfile), and
[Ollama local API](https://docs.ollama.com/api/introduction).

## Run sequence

1. From the source workspace, run
   `uv run python -m hydroshield.pipelines.prepare_water_quality_mvp --root "$HOME/Desktop/HydroShield-data"`.
2. Review `~/Desktop/HydroShield-data/data/reports/water_quality/` and its checksum
   manifest.
3. Use `hydroshield_water_quality_mvp.ipynb` for Colab EDA; keep it on CPU.
4. Use `hydroshield_colab_gpu_segmentation.ipynb` for the active paired
   image/mask segmentation path.
5. The archived `archive/hydroshield_llm_qlora_colab.ipynb` may run only on a
   Colab NVIDIA GPU and only
   after the curated JSONL and authorization gates pass.
6. Promote no artifact until the relevant grouped holdout, calibration, leakage,
   memory, latency, and human-release evidence exists.

## Scores in the BATADAL replay

BATADAL is a public simulation with tank levels and pressures only. `src/hydroshield/evaluation/batadal_replay.py` scores it offline. Each score keeps the same calibration and needs two hours in a row above its threshold.

| Score | Attack windows found, of 5 | False reviews on 46 normal days | Review starts in total | Use |
| --- | --- | --- | --- | --- |
| Largest scaled deviation | 0 | 0 | 0 | Main check |
| PCA residual | 4 | 0 | 45 | Exploratory |
| Weighted MSE | 2 | 0 | 2 | Exploratory, always beside the main check |
| Huber | 2 | 0 | 4 | Exploratory |

All four were compared on the same labelled file, so none of them is proven. RMSE only describes how far a period lies from normal. It says nothing about control, energy or water quality.

People see three states: **Normal**, **Needs human review** and **Sensor degraded**. There is no 0 to 100 index.

Chlorine and turbidity have their own excursion scores. Chlorine counts both sides of its band. Turbidity counts the high side only. BATADAL has neither signal, so nothing is scored there. The limits in [site_bands.yaml](../configs/site_bands.yaml) are empty until a site supplies them with a source document. Each data source is scored alone.
