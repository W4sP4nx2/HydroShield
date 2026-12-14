from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from hydroshield.mcp_client import HydroShieldApiClient


def langchain_available() -> bool:
    try:
        import langchain_core  # noqa: F401
    except ImportError:
        return False
    return True


def build_research_runnable(
    direct_workflow: Callable[[dict[str, Any]], dict[str, Any]],
):
    """Wrap the canonical typed workflow for offline framework comparison only."""
    try:
        from langchain_core.runnables import RunnableLambda
    except ImportError as exc:
        raise RuntimeError(
            "Install backend/requirements-agent-research.txt for the optional "
            "LangChain comparison arm"
        ) from exc
    return RunnableLambda(direct_workflow)


def build_reviewer():
    """Replay the deterministic pretraining decision without changing authority."""
    from .pretraining import run_pretraining_review

    def decision(payload: dict[str, Any]) -> dict[str, Any]:
        return run_pretraining_review(payload).to_dict()

    return build_research_runnable(decision)


def build_evidence_lookup(client: HydroShieldApiClient):
    """Validate and retrieve through the same authenticated edge route. No write tools."""
    from backend.app.schemas import EvidenceSearchRequest, EvidenceSearchResponse
    from hydroshield.mcp_client import EvidenceSearchInput, ResponseFormat

    if not langchain_available():
        raise RuntimeError(
            "Install backend/requirements-agent-research.txt in a research environment"
        )
    from langchain_core.runnables import RunnableLambda

    def validate(payload: dict[str, Any]) -> EvidenceSearchInput:
        request = EvidenceSearchInput.model_validate(payload)
        if request.response_format != ResponseFormat.JSON:
            raise ValueError("structured policy matches are required")
        EvidenceSearchRequest.model_validate(request.model_dump(exclude={"response_format"}))
        return request

    async def retrieve(request: EvidenceSearchInput) -> dict[str, Any]:
        result = await client.search_evidence(request)
        response = EvidenceSearchResponse.model_validate(result, strict=True)
        if (
            not response.release_id.strip()
            or len(response.matches) != response.count
            or response.count > request.limit
        ):
            raise ValueError("invalid evidence response")
        if any(
            (row.basin_id, row.jurisdiction) != (request.basin_id, request.jurisdiction)
            for row in response.matches
        ):
            raise ValueError("evidence outside requested scope")
        requested = request.applicable_policy_ids
        if requested is not None and any(row.id not in requested for row in response.matches):
            raise ValueError("evidence outside requested policy IDs")
        return response.model_dump(mode="json")

    return RunnableLambda(validate) | RunnableLambda(retrieve)
