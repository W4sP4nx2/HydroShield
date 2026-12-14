# Archived: local HydroShield data to a Google Colab TPU

This runbook is retained for experiment history. The supported path is now the
[Colab GPU segmentation runbook](COLAB_GPU_SEGMENTATION_RUNBOOK.md) under
[ADR-007](ADR-007-COLAB-GPU-AND-AUTOLABELER-BOUNDARY.md).

The archived notebook is
[the Colab TPU notebook](notebooks/archive/hydroshield_colab_tpu.ipynb). When it
was active, the
repository and approved segmentation data are on the local Mac. Colab cannot
read a Mac path directly. The notebook crosses that boundary explicitly with a
browser upload or a Google Drive mount.

## What to prepare locally

Create two separate ZIP files:

1. A code ZIP containing the HydroShield repository. Exclude `.env`, `.venv`,
   caches, raw private data, and model artifacts. The shared preprocessor under
   `backend/app/vision/` must remain in the code archive because both training
   and serving import it.
2. A data ZIP containing exactly one `manifest.csv` and its referenced image
   and mask files. Manifest paths should be relative to the manifest location.

The data archive should resemble:

```text
hydroshield-dataset/
├── manifest.csv
├── images/
│   ├── frame-0001.jpg
│   └── frame-0002.jpg
└── masks/
    ├── frame-0001.png
    └── frame-0002.png
```

The manifest is the contract, not merely a file list. It must include the
dataset revision and license, `site_id`, `camera_id`, real `sequence_id` and
`group_id`, and the declared train/calibration/test split. A basin or capture
group cannot appear in more than one split.

The Water Quality CSV visible in the supplied screenshot is a different data
modality. Columns such as pH, hardness, solids and potability can support a
later tabular telemetry model; they cannot supervise a pixel segmentation
model. Do not convert those rows into fake images or masks.

## Colab sequence

1. Upload `hydroshield_colab_tpu.ipynb` to Colab.
2. Select **Runtime → Change runtime type → TPU**, then restart the runtime.
3. Run the runtime cell before importing `torch`. It installs `torch_tpu` only
   when absent, verifies that the registered accelerator is `tpu`, and records
   the visible device count. Factory-reset the runtime if `torch` was imported
   before a missing TorchTPU package could be installed.
4. Upload the code ZIP. For a small data ZIP, use the browser path. For a large
   data ZIP, upload it to Drive once, select the Drive path, and extract it to
   `/content` before training.
5. Pass the manifest audit and visually inspect the reverse-normalized overlay.
6. Enable the ten-image overfit gate. It deliberately uses one native TPU
   device so the diagnostic still means exactly ten images.
7. Only after reviewing that report, enable warm training. The runner uses the
   public native `torch.device("tpu")` path. It records the visible TPU count but
   deliberately avoids TorchTPU's unstable internal multi-chip launcher.
8. Download the evidence ZIP. Run ONNX export/parity and Mac latency/RSS gates
   separately; TPU completion is not deployment approval.

## Why the notebook does not install the project normally

The project dependency file pins a Mac/Kaggle PyTorch stack. Native TorchTPU
currently requires PyTorch 2.11 or newer. Installing the project with all
dependencies could downgrade the Colab runtime to the Mac/Kaggle pin. The
notebook adds the repository to `PYTHONPATH` and installs only missing
non-accelerator libraries after the TorchTPU runtime check.

[Colab's official input/output notebook](https://colab.research.google.com/notebooks/io.ipynb)
documents both `files.upload()` and Drive mounting. Google's
[PyTorch on Cloud TPU guide](https://docs.cloud.google.com/tpu/docs/pytorch-on-tpu)
documents native TorchTPU and states that it replaces PyTorch/XLA. Treat the
browser runtime as ephemeral and return reports and weights before
disconnecting.
