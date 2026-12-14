from __future__ import annotations

import os
from enum import StrEnum
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field


class ResponseFormat(StrEnum):
    JSON = "json"
    MARKDOWN = "markdown"


class EvidenceSearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query_text: str = Field(min_length=2, max_length=2_000)
    basin_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    jurisdiction: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    case_time_utc: str = Field(min_length=20, max_length=40)
    applicable_policy_ids: list[str] | None = Field(default=None, max_length=100)
    limit: int = Field(default=5, ge=1, le=20)
    response_format: ResponseFormat = ResponseFormat.JSON


class AuditRecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    record_type: Literal["REVIEW_DISPOSITION", "CASE_STATUS", "EVIDENCE_NOTE"]
    status: Literal[
        "DRAFT",
        "NEEDS_HUMAN_REVIEW",
        "ACKNOWLEDGED",
        "HELD",
        "CLOSED",
    ]
    note: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)


class ReviewProposalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    review_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    basin_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    jurisdiction: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
    summary: str = Field(min_length=1, max_length=500)
    proposed_record: AuditRecordInput


class HydroShieldApiClient:
    """Loopback-only client used by the isolated MCP process."""

    def __init__(
        self,
        base_url: str,
        token: str | None,
        *,
        timeout_seconds: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        parsed = urlparse(base_url)
        if (
            parsed.username is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
            or parsed.scheme != "http"
            or parsed.hostname
            not in {
                "127.0.0.1",
                "localhost",
                "::1",
            }
        ):
            raise ValueError("MCP API URL must be an HTTP loopback address")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    @classmethod
    def from_env(cls) -> "HydroShieldApiClient":
        return cls(
            os.getenv("HYDROSHIELD_MCP_API_URL", "http://127.0.0.1:8000"),
            os.getenv("HYDROSHIELD_MCP_TOKEN") or None,
        )

    async def get_readiness(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/system/status")

    async def get_public_satellite_context(self) -> dict[str, Any]:
        return await self._request("GET", "/v1/research/satellite-context")

    async def search_evidence(self, request: EvidenceSearchInput) -> dict[str, Any]:
        payload = request.model_dump(mode="json", exclude={"response_format"})
        result = await self._request("POST", "/v1/evidence/search", json=payload)
        if request.response_format == ResponseFormat.MARKDOWN:
            matches = result.get("matches", [])
            lines = [f"# Scoped evidence ({len(matches)} matches)"]
            for match in matches:
                lines.append(f"- {match.get('id', 'unknown')}: score {match.get('score', 0):.3f}")
            result = {"markdown": "\n".join(lines), "metadata": result}
        return result

    async def get_review(self, review_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/v1/reviews/{review_id}")

    async def propose_audit_record(self, request: ReviewProposalInput) -> dict[str, Any]:
        return await self._request("POST", "/v1/reviews", json=request.model_dump(mode="json"))

    async def commit_approved_record(
        self,
        review_id: str,
        approval_receipt: str,
        record: AuditRecordInput,
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/reviews/{review_id}/commit",
            json={
                "approval_receipt": approval_receipt,
                "record": record.model_dump(mode="json"),
            },
        )

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout_seconds,
            transport=self.transport,
            trust_env=False,
            follow_redirects=False,
            headers=headers,
        ) as client:
            response = await client.request(method, path, **kwargs)
        if response.is_redirect:
            raise RuntimeError("HydroShield loopback client rejected a redirect")
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise RuntimeError(
                f"HydroShield API returned {response.status_code}: {detail}. "
                "Check the principal role, release readiness, and requested scope."
            )
        payload = response.json()
        if not isinstance(payload, dict):
            raise RuntimeError("HydroShield API returned a non-object response")
        return payload
