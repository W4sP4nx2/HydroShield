from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
from typing import Any, Literal

from .public_indicator_receipt import read_public_snapshot

from .mcp_client import (
    AuditRecordInput,
    EvidenceSearchInput,
    HydroShieldApiClient,
    ResponseFormat,
    ReviewProposalInput,
)

CHARACTER_LIMIT = 25_000


def _bounded(payload: dict[str, Any]) -> dict[str, Any]:
    import json

    encoded = json.dumps(payload, sort_keys=True)
    if len(encoded) <= CHARACTER_LIMIT:
        return payload
    return {
        "truncated": True,
        "message": (
            "Response exceeded the MCP character limit. Reduce the result limit "
            "or narrow the basin, jurisdiction, time, and policy filters."
        ),
    }


def _upstream(path: Path, minutes: int) -> dict[str, Any]:
    """Read only the allowlisted study. Recheck the exact bytes on every request."""
    unavailable = {
        "status": "UNAVAILABLE",
        "deployment_authorized": False,
        "message": "Restore the approved v5 indicator receipt and restart the server.",
    }
    try:
        packet, sha = read_public_snapshot(path)
    except (OSError, ValueError):
        return unavailable
    if (
        packet["schema_version"] != 5
        or type(minutes) is not int
        or minutes not in (30, 120)
    ):
        return unavailable
    upstream = packet["review_timing"]["upstream"]
    monthly = upstream["monthly"]
    return _bounded(
        {
            "status": "RESEARCH_ONLY",
            "deployment_authorized": False,
            "schema_version": packet["schema_version"],
            "receipt_sha256": sha,
            "evidence_sha256": packet["evidence_sha256"],
            "decision": packet["decision"],
            "station_id": upstream["station_id"],
            "station": "Hackberry Bay",
            "year_utc": 2025,
            "horizon_min": minutes,
            "jump_count": upstream["jump_count"],
            "monthly_csv_sha256": monthly["sha256"],
            "comparisons": monthly["tests"],
            "wins_over_both_controls": monthly["joint_wins"],
            "comparison": monthly[str(minutes)],
            "candidate_inputs": "Bayou Perot level + Davis Pond flow"
            if minutes == 30
            else "Bayou Perot level",
            "protocol": "Frozen LoRA plus upstream inputs at least 60 minutes old. Current uses turbidity alone. "
            "Quota gives equal reviews per method from January through December, matched retrospectively. "
            "Early jumps have at least 60 minutes of warning. False reviews are sensor outcomes.",
            "limits": "July to September had no shared reviews. The two extra short-window catches occurred "
            "above the fitted flow range. Local receipt times and operator outcomes are unknown.",
            "follow_up": upstream["follow_up"],
        }
    )


def _register_upstream(mcp: Any, path: Path) -> None:
    @mcp.tool(
        name="hydroshield_get_upstream_comparison",
        annotations={
            "title": "Compare Hackberry Bay sudden jumps at equal workload",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def comparison(horizon_min: Literal[30, 120]) -> dict[str, Any]:
        """Read one historical monthly comparison. Use 30 or 120 minutes.

        Returns review quotas, jumps, total rises, false, repeat and unknown counts for
        LoRA, current turbidity and the upstream candidate, with provenance and limits.
        UNAVAILABLE requires an approved study. Never use the result as a live alert.
        """
        return await asyncio.to_thread(_upstream, path, horizon_min)


def create_server(
    client: HydroShieldApiClient | None = None, *, public_only: bool = False
):
    """Create the local stdio MCP server without importing it into the edge API."""
    try:
        from mcp.server import MCPServer
    except ImportError as exc:
        if not public_only:
            raise RuntimeError(
                "Install backend/requirements-mcp.txt before starting HydroShield MCP"
            ) from exc
        # Permit the isolated read-only demo on the earlier SDK. Never enable writes on it.
        from mcp.server.fastmcp import FastMCP as MCPServer

    mcp = MCPServer("hydroshield_mcp")
    path = os.getenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT")
    if path:
        _register_upstream(mcp, Path(path).absolute())
    if public_only:
        if not path:
            raise ValueError(
                "Set HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT to the approved v5 study"
            )
        return mcp
    api = client or HydroShieldApiClient.from_env()

    @mcp.tool(
        name="hydroshield_get_readiness",
        annotations={
            "title": "Get HydroShield Readiness",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def get_readiness() -> dict[str, Any]:
        """Return release, model, RAG, authorization, and write-gate readiness."""
        return _bounded(await api.get_readiness())

    @mcp.tool(
        name="hydroshield_get_public_satellite_context",
        annotations={
            "title": "Get Historical Public Satellite Context",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def get_public_satellite_context() -> dict[str, Any]:
        """Read the configured historical satellite receipt and its claim limits."""
        return _bounded(await api.get_public_satellite_context())

    @mcp.tool(
        name="hydroshield_search_evidence",
        annotations={
            "title": "Search Approved HydroShield Evidence",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def search_evidence(
        query_text: str,
        basin_id: str,
        jurisdiction: str,
        case_time_utc: str,
        applicable_policy_ids: list[str] | None = None,
        limit: int = 5,
        response_format: str = "json",
    ) -> dict[str, Any]:
        """Search only release-approved SOP evidence inside one exact scope."""
        request = EvidenceSearchInput(
            query_text=query_text,
            basin_id=basin_id,
            jurisdiction=jurisdiction,
            case_time_utc=case_time_utc,
            applicable_policy_ids=applicable_policy_ids,
            limit=limit,
            response_format=ResponseFormat(response_format),
        )
        return _bounded(await api.search_evidence(request))

    @mcp.tool(
        name="hydroshield_get_review",
        annotations={
            "title": "Get HydroShield Review",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def get_review(review_id: str) -> dict[str, Any]:
        """Read one review proposal, approval status, and audit-record receipt."""
        return _bounded(await api.get_review(review_id))

    @mcp.tool(
        name="hydroshield_propose_audit_record",
        annotations={
            "title": "Propose HydroShield Audit Record",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    )
    async def propose_audit_record(
        review_id: str,
        basin_id: str,
        jurisdiction: str,
        summary: str,
        record_type: str,
        status: str,
        note: str,
        evidence_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create an inert proposal; a separate human must approve before commit."""
        record = AuditRecordInput(
            record_type=record_type,
            status=status,
            note=note,
            evidence_ids=evidence_ids or [],
        )
        request = ReviewProposalInput(
            review_id=review_id,
            basin_id=basin_id,
            jurisdiction=jurisdiction,
            summary=summary,
            proposed_record=record,
        )
        return _bounded(await api.propose_audit_record(request))

    @mcp.tool(
        name="hydroshield_commit_approved_record",
        annotations={
            "title": "Commit Approved HydroShield Record",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": False,
        },
    )
    async def commit_approved_record(
        review_id: str,
        approval_receipt: str,
        record_type: str,
        status: str,
        note: str,
        evidence_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Commit exactly the human-approved audit record; never control equipment."""
        record = AuditRecordInput(
            record_type=record_type,
            status=status,
            note=note,
            evidence_ids=evidence_ids or [],
        )
        return _bounded(
            await api.commit_approved_record(
                review_id,
                approval_receipt,
                record,
            )
        )

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run HydroShield MCP over local stdio."
    )
    parser.add_argument(
        "--public-only",
        action="store_true",
        help="Expose only the historical comparison",
    )
    create_server(public_only=parser.parse_args().public_only).run()


if __name__ == "__main__":
    main()
