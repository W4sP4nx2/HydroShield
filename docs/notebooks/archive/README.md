# Archived experiment notebooks

These notebooks are preserved for traceability and test coverage. They are not
the supported training path and must not be used as project status evidence.

| Notebook | Archived because |
| --- | --- |
| `hydroshield_colab_tpu.ipynb` | The active public vision experiment now uses the simpler PyTorch CUDA path on Colab. |
| `hydroshield_tensorflow_nvidia_gpu.ipynb` | This is a framework ablation whose Keras artifact is not the ONNX model authority. |
| `hydroshield_llm_qlora_colab.ipynb` | LLM fine-tuning is not required for the deterministic evidence and segmentation MVP. |

The canonical notebook is
[`../hydroshield_colab_gpu_segmentation.ipynb`](../hydroshield_colab_gpu_segmentation.ipynb).
ADR-007 records the decision.
