"""Dataset-independent evaluation primitives for HydroShield segmentation.

Import concrete helpers from ``hydroshield.evaluation.metrics`` or
``hydroshield.evaluation.evaluator``. Keeping package import side-effect free
also allows either module to run cleanly with ``python -m``.
"""
from .rag_agent_metrics import retrieval_metrics, safety_gate_summary

__all__ = ["retrieval_metrics", "safety_gate_summary"]
