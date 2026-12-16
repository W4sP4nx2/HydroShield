from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

import httpx

from ..schemas import EvidenceMatch, OperatorAlertCard
from .presentation import CitedExcerpt, PresentationSpec, PresentationText

SYSTEM_PROMPT = """You format verified water-infrastructure evidence.
Use only the supplied telemetry, historical incidents, and SOP context.
Never invent a threshold, measurement, regulation, citation, or action.
Every cited_sop_id must exactly match an SOP ID in the supplied context.
Copy recommended_actions verbatim from the supplied allowed_actions lists.
Return only JSON matching the provided schema."""

BRIEF_SYSTEM_PROMPT = """You select and summarize verified procedure passages.
Use only the supplied excerpts. Never invent facts, thresholds, or citations.
Every entry in cited_chunk_ids must exactly match a chunk_id from the supplied excerpts.
Return only JSON matching the provided schema."""


class OllamaSynthesizer:
    def __init__(
        self,
        url: str,
        model: str = "qwen2.5:1.5b",
        timeout_seconds: float = 30.0,
    ):
        parsed = urlparse(url)
        if parsed.scheme != "http" or parsed.hostname not in {
            "127.0.0.1",
            "localhost",
            "::1",
        }:
            raise ValueError("Ollama URL must be an HTTP loopback address")
        self.url = url
        self.model = model
        self.timeout_seconds = timeout_seconds

    async def synthesize(
        self,
        telemetry: dict[str, Any],
        sop_chunks: list[EvidenceMatch],
        visual_matches: list[EvidenceMatch],
    ) -> OperatorAlertCard:
        context = {
            "telemetry": telemetry,
            "historical_incidents": [item.model_dump() for item in visual_matches],
            "sop_context": [item.model_dump() for item in sop_chunks],
        }
        request_body = {
            "model": self.model,
            "stream": False,
            "format": OperatorAlertCard.model_json_schema(),
            "keep_alive": "60s",
            "options": {"temperature": 0.0, "num_ctx": 2048},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(context, separators=(",", ":"))},
            ],
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(self.url, json=request_body)
            response.raise_for_status()
        content = response.json()["message"]["content"]
        return OperatorAlertCard.model_validate_json(content)

    def format_brief(
        self,
        spec: PresentationSpec,
        excerpts: tuple[CitedExcerpt, ...],
    ) -> PresentationText:
        """Format a cited brief or select a passage from scoped excerpts via loopback Ollama."""
        context = {
            "task": spec.task,
            "language": spec.language,
            "excerpts": [item.model_dump() for item in excerpts],
        }
        request_body = {
            "model": self.model,
            "stream": False,
            "format": PresentationText.model_json_schema(),
            "keep_alive": "60s",
            "options": {"temperature": 0.0, "num_ctx": 2048},
            "messages": [
                {"role": "system", "content": BRIEF_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(context, separators=(",", ":"))},
            ],
        }
        with httpx.Client(timeout=self.timeout_seconds) as client:
            response = client.post(self.url, json=request_body)
            response.raise_for_status()
        content = response.json()["message"]["content"]
        return PresentationText.model_validate_json(content)
