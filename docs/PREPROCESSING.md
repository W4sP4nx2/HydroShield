# Shared input preprocessing and proof

`backend/app/vision/preprocess.py` is the single NumPy/OpenCV implementation used by Colab/Kaggle CUDA training and the local ONNX segmenter. It imports no PyTorch, Transformers, FastAPI, or model code.

## Deterministic path

1. `cv2.imread(..., IMREAD_COLOR)` loads BGR. Decode failures raise `SensorDegradedError`.
2. `cv2.cvtColor(..., COLOR_BGR2RGB)` performs the only channel swap.
3. Original RGB quality is measured before augmentation or ONNX loading:
   - grayscale variance below `5.0` is degraded;
   - grayscale white-pixel fraction above `0.95`, using level `250`, is degraded.
4. The image is aspect-preserving letterboxed to `512 × 512` with `INTER_LINEAR`.
5. A mask uses the identical spatial transform with `INTER_NEAREST`. Valid source pixels remain `0` or `1`; padding is `255` so it is excluded from loss and metrics rather than taught as artificial background.
6. RGB is scaled to `[0,1]`, normalized by ImageNet mean `[0.485, 0.456, 0.406]` and standard deviation `[0.229, 0.224, 0.225]`, transposed to contiguous `NCHW`, and returned as `float32`.
7. Edge logits are converted to a probability map, resized to the `512 × 512` model canvas, unpadded, and restored to original camera coordinates before thresholding and shoreline extraction.

Missing `basin_id` remains a Pydantic request error (`HTTP 422`). A corrupt, flat, or blown-out frame returns `status="SENSOR_DEGRADED"` with `vision=null` before ONNX, retrieval, or Ollama runs.

## Training-only augmentation

The same module supplies paired augmentation. The training dataset refuses augmentation when any row is not in the `train` split. Calibration, test, zero-shot, overfit, smoke, and edge paths are deterministic.

- horizontal flip changes image and mask together; it checks left/right invariance and does not solve vertical-position bias;
- brightness and contrast are bounded to ±15%;
- Gaussian noise is optional and bounded;
- synthetic elliptical glint and polygonal shadow modify RGB only;
- the mask values are unchanged by every photometric operation.

## Four-part proof

### 1. Tensor and mask invariants

Automated tests establish:

```text
tensor shape:       [1, 3, 512, 512]
tensor dtype:       float32
finite values:      required
theoretical range:  inside [-2.5, 2.7]
valid mask content: subset of {0, 1}
letterbox padding:  255 (ignored)
```

Unknown source mask values fail closed in the data-contract audit.

### 2. Reverse-normalized overlay

Run this on a reviewed image-mask pair:

```bash
python -m hydroshield.cli.preprocess_check \
  --image /path/to/frame.png \
  --mask /path/to/mask.png \
  --dataset mastr1325 \
  --contract configs/data_contract.yaml \
  --overlay artifacts/reports/preprocess-overlay.png
```

The command prints shape, dtype, range, quality, channel-order, and mask-label evidence and writes an RGB overlay. A human must confirm that it is not flipped, transposed, padded incorrectly, or displaced.

### 3. Ten-image overfit

The accelerator hook disables augmentation for ten fixed pairs, checks finite nonzero gradients, records all-background/all-water baselines, and reports whether the student beats the best trivial Water IoU. The Colab notebook runs this exact-ten-image diagnostic on one native TPU device before warm training. The proposed 50 epochs and `mIoU > 0.95` remain a diagnostic target until a real run and visual overlay review exist.

### 4. PyTorch/ONNX parity

Parity uses the exact same preprocessed NumPy tensor and requires named `logits` and `embedding` outputs with identical shapes. Export FP32 first. Record the maximum and mean absolute differences for the actual provider. FP16 artifact size and a `<1e-4` tolerance are hypotheses to measure, not facts to hard-code.

## Verified automated coverage

Tests cover BGR→RGB, quality rejection, corrupt decoding, letterbox geometry, linear image interpolation, nearest-neighbor mask labels, normalization bounds, reverse normalization, overlay locality, train-only augmentation, probability unletterboxing, ONNX bypass for degraded frames, HTTP 422 metadata rejection, and `SENSOR_DEGRADED` API behavior.
