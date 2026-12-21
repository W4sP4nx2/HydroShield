"""A bounded Streamable HTTP client for three public, read-only MCP probes."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date
import json
import math
import re

import httpx


@dataclass(frozen=True)
class Plugin:
    url: str
    tool: str
    arguments: dict


# No destination, tool name, query argument or provider header comes from the browser.
# HydroShield's own MCP server (backend/agents_mcp.py, scripts/run_mcp.sh --http), on this computer only.
# The query only tells the two plugins apart in logs and tests. The server ignores it.
OWN_SERVER = "http://127.0.0.1:8791/mcp"
PLUGINS = {
    "earthdata": Plugin("https://cmr.earthdata.nasa.gov/mcp/v1", "get_collections",
                        {"keyword": "GPM IMERG", "limit": 1}),
    # It calls Open-Meteo and the Water Quality Portal itself (backend/public_data.py), with fixed requests.
    "discharge": Plugin(OWN_SERVER + "?plugin=discharge", "get_river_discharge", {}),
    "samples": Plugin(OWN_SERVER + "?plugin=samples", "count_turbidity_results", {}),
}
VERSION = "2025-11-25"
LIMIT = 512 * 1024


class PluginError(Exception):
    """Only local error codes can cross the browser boundary."""


async def _chunks(reply: httpx.Response):
    size = 0
    async for part in reply.aiter_bytes():
        size += len(part)
        if size > LIMIT:
            raise PluginError("invalid")
        yield part


async def _message(reply: httpx.Response, number: int) -> dict:
    mime = reply.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime == "application/json":
        message = json.loads(b"".join([part async for part in _chunks(reply)]))
    elif mime == "text/event-stream":
        # Stop at the matching event. A server may keep the SSE connection open.
        buf = b""
        data = []
        message = None
        async for chunk in _chunks(reply):
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.rstrip(b"\r")
                if line.startswith(b"data:"):
                    data.append(line[5:].lstrip(b" "))
                elif not line and data:
                    event = json.loads(b"\n".join(data))
                    data.clear()
                    if isinstance(event, dict) and event.get("id") == number:
                        message = event
                        break
            if message is not None:
                break
    else:
        raise PluginError("invalid")
    if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or
            type(message.get("id")) is not int or message["id"] != number or
            "error" in message or not isinstance(message.get("result"), dict)):
        raise PluginError("invalid")
    return message["result"]


def sample(name: str, result: dict) -> dict:
    """Discard free text, instructions, source records and remote metadata."""
    if result.get("isError", False) is not False:
        raise PluginError("sample")
    data = result.get("structuredContent")
    if not isinstance(data, dict):
        raise PluginError("sample")
    if name == "earthdata":
        total = data.get("total_hits")
        if (data.get("status") == "success" and type(total) is int and total > 0 and
                isinstance(data.get("collections"), list) and data["collections"]):
            return {"count": total}
    if name == "samples":
        count = data.get("count")
        if data.get("characteristic") == "Turbidity" and type(count) is int and 0 <= count < 10**9:
            return {"count": count}
    if name == "discharge":
        days = data.get("days")
        units = data.get("units")
        if (isinstance(units, dict) and units.get("river_discharge") == "m³/s" and
                isinstance(days, list) and len(days) == 1 and isinstance(days[0], dict)):
            value = days[0].get("river_discharge")
            day = days[0].get("date")
            if (type(value) in (int, float) and 0 <= value < 1e9 and math.isfinite(value)
                    and isinstance(day, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", day)):
                return {"value": value, "date": date.fromisoformat(day).isoformat()}
    raise PluginError("sample")


@dataclass
class Connection:
    name: str
    session: str | None = field(default=None, repr=False)
    sequence: int = 0

    def headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json, text/event-stream", "Accept-Encoding": "identity"}
        if self.sequence:
            headers["MCP-Protocol-Version"] = VERSION
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        return headers

    async def send(self, client: httpx.AsyncClient, method: str, params: dict) -> dict:
        headers = self.headers()
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        notify = method == "notifications/initialized"
        if not notify:
            self.sequence += 1
            message["id"] = self.sequence
        async with client.stream("POST", PLUGINS[self.name].url, json=message, headers=headers) as reply:
            if reply.status_code == 429:
                raise PluginError("limit")
            if reply.status_code in (401, 403):
                raise PluginError("denied")
            if reply.status_code == 404 and self.session:
                raise PluginError("expired")
            if not reply.is_success:
                raise PluginError("unavailable")
            if notify:
                return {}
            if method == "initialize":
                token = reply.headers.get("mcp-session-id")
                if token is not None and not re.fullmatch(r"[!-~]{1,512}", token):
                    raise PluginError("invalid")
                self.session = token
            return await _message(reply, self.sequence)

    async def connect(self, client: httpx.AsyncClient) -> None:
        reply = await self.send(client, "initialize", {
            "protocolVersion": VERSION, "capabilities": {},
            "clientInfo": {"name": "HydroShield", "version": "0.1.0"},
        })
        capabilities = reply.get("capabilities")
        if (reply.get("protocolVersion") != VERSION or not isinstance(capabilities, dict)
                or not isinstance(capabilities.get("tools"), dict)):
            raise PluginError("unsupported")
        await self.send(client, "notifications/initialized", {})
        found = (await self.send(client, "tools/list", {})).get("tools")
        if not isinstance(found, list) or not any(
            isinstance(item, dict) and item.get("name") == PLUGINS[self.name].tool for item in found
        ):
            raise PluginError("unsupported")

    async def test(self, client: httpx.AsyncClient) -> dict:
        plugin = PLUGINS[self.name]
        result = await self.send(client, "tools/call", {"name": plugin.tool, "arguments": plugin.arguments})
        return sample(self.name, result)

    async def close(self, client: httpx.AsyncClient) -> bool:
        if self.session is None:
            return True
        try:
            async with asyncio.timeout(4), client.stream("DELETE", PLUGINS[self.name].url, headers=self.headers()) as r:
                return r.is_success or r.status_code == 404
        except (httpx.HTTPError, TimeoutError):
            return False
        finally:
            self.session = None
