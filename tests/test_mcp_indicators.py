"""MCP registration and parity checks that need no external services."""

import asyncio
import json
from pathlib import Path
import sys
from types import ModuleType

import pytest

from hydroshield.mcp_server import create_server

OUT = Path(__file__).resolve().parents[1] / "outputs"
STUDY = OUT / "HydroShield-public-study-v5.json"
TOOL = "hydroshield_get_upstream_comparison"


class Registry:
    def __init__(self, name):
        self.tools = {}

    def tool(self, *, name, annotations):
        def decorate(callback):
            self.tools[name] = callback, annotations
            return callback

        return decorate


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setitem(sys.modules, "mcp", ModuleType("mcp"))
    module = ModuleType("mcp.server")
    module.MCPServer = Registry
    monkeypatch.setitem(sys.modules, "mcp.server", module)
    monkeypatch.delenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", raising=False)


def test_legacy_toolset_is_opt_in_and_never_exposed_in_public_mode(
    registry, monkeypatch
):
    assert TOOL not in create_server(client=object()).tools
    with pytest.raises(ValueError, match="HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT"):
        create_server(public_only=True)
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", str(STUDY))
    assert TOOL in create_server(client=object()).tools
    monkeypatch.setenv("HYDROSHIELD_MCP_API_URL", "https://invalid.example")
    tools = create_server(public_only=True).tools
    assert set(tools) == {TOOL}
    options = tools[TOOL][1]
    assert options["readOnlyHint"] and options["idempotentHint"]
    assert not options["openWorldHint"] and not options["destructiveHint"]


@pytest.mark.parametrize("minutes", [30, 120])
def test_public_results_are_pinned_and_never_stale(
    registry, monkeypatch, tmp_path, minutes
):
    path = tmp_path / "study.json"
    path.write_bytes(STUDY.read_bytes())
    monkeypatch.setenv("HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT", str(path))
    compare = create_server(public_only=True).tools[TOOL][0]
    row = asyncio.run(compare(minutes))
    packet = json.loads(STUDY.read_bytes())
    assert (
        row["comparison"]
        == packet["review_timing"]["upstream"]["monthly"][str(minutes)]
    )
    assert row["wins_over_both_controls"] == 0 and row["comparisons"] == 96
    assert row["evidence_sha256"] == packet["evidence_sha256"]
    assert len(json.dumps(row)) < 3000 and row["deployment_authorized"] is False
    assert asyncio.run(compare(90))["status"] == "UNAVAILABLE"
    for replacement in (
        STUDY.read_bytes() + b" ",
        (OUT / "HydroShield-public-study-v4.json").read_bytes(),
    ):
        path.write_bytes(replacement)
        error = asyncio.run(compare(minutes))
        assert error["status"] == "UNAVAILABLE" and "comparison" not in error
        assert str(path) not in str(error)
    path.write_bytes(STUDY.read_bytes())
    assert asyncio.run(compare(minutes)) == row
