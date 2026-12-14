"""Check public-only MCP over stdio in an isolated child. No network or secret is needed."""

import asyncio
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "outputs/HydroShield-public-study-v5.json"
TOOL = "hydroshield_get_upstream_comparison"


def answers(a, b):
    def pair(fn):
        return ",".join(str(fn(x)) for x in (a, b))

    def passes(row):
        c = row["candidate"]
        return all(
            c["jumps"] > ref["jumps"]
            and c["false"] <= ref["false"]
            and c["unknown"] <= ref["unknown"]
            for ref in (row["current"], row["lora"])
        )

    return [
        str(a["reviews_each"] - b["reviews_each"]),
        pair(lambda r: r["candidate"]["jumps"] - r["lora"]["jumps"]),
        pair(lambda r: r["candidate"]["false"] - r["current"]["false"]),
        pair(lambda r: r["candidate"]["early_jumps"]),
        str(sum(i == j == 0 for i, j in zip(a["quota"], b["quota"], strict=True))),
        pair(lambda r: r["current"]["all_rises"] - r["candidate"]["all_rises"]),
        ",".join(str(h) for h, r in ((30, a), (120, b)) if r["candidate"]["repeat"]),
        str(b["candidate"]["unknown"] - a["candidate"]["unknown"]),
        str(sum(map(passes, (a, b)))),
    ]


async def verify(directory):
    active = Path(directory) / "public.json"
    raw = STUDY.read_bytes()
    active.write_bytes(raw)
    study = json.loads(raw)
    public = study["review_timing"]["upstream"]["monthly"]
    cfg = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hydroshield.mcp_server", "--public-only"],
        cwd=directory,
        env={
            "PYTHONPATH": str(ROOT / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "HYDROSHIELD_PUBLIC_INDICATOR_RECEIPT": str(active),
        },
    )
    async with stdio_client(cfg) as pipes, ClientSession(*pipes) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        assert [t.name for t in tools] == [TOOL] and tools[0].annotations.readOnlyHint

        async def get(h):
            result = await session.call_tool(TOOL, {"horizon_min": h})
            assert not result.isError
            return result.structuredContent or json.loads(result.content[0].text)

        short, long = await get(30), await get(120)
        for h, r in ((30, short), (120, long)):
            assert (
                r["comparison"] == public[str(h)]
                and r["receipt_sha256"] == sha256(raw).hexdigest()
            )
            assert r["horizon_min"] == h and r["deployment_authorized"] is False
            assert (
                r["monthly_csv_sha256"]
                == sha256(
                    (
                        ROOT / "outputs/Station-replay/upstream/monthly/matched.csv"
                    ).read_bytes()
                ).hexdigest()
            )
        assert short["decision"] == long["decision"]
        assert (await session.call_tool(TOOL, {"horizon_min": 90})).isError
        for data in (
            raw + b" ",
            (ROOT / "outputs/HydroShield-public-study-v4.json").read_bytes(),
        ):
            active.write_bytes(data)
            result = await get(30)
            assert result["status"] == "UNAVAILABLE" and "comparison" not in result
        active.write_bytes(raw)
        assert await get(30) == short
    guide = (
        (ROOT / "docs/MCP_INDICATORS.md").read_text().split("```xml")[1].split("```")[0]
    )
    expected = [
        node.text for node in ElementTree.fromstring(guide).findall("qa_pair/answer")
    ]
    solved = answers(short["comparison"], long["comparison"]) + [long["decision"]]
    assert solved == expected and len(expected) == 10
    return dict(
        sdk=version("mcp"),
        mode="public-only",
        transport="stdio",
        tools=[TOOL],
        receipt_sha256=sha256(raw).hexdigest(),
        compared_horizons_min=[30, 120],
        rejected_horizon_min=90,
        alteration_rejected=True,
        swap_rejected=True,
        restored=True,
        deterministic_answers=solved,
        language_model_used=False,
        network_used=False,
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Do not disable assertions")
    with TemporaryDirectory() as d:
        print(
            json.dumps(asyncio.run(asyncio.wait_for(verify(d), timeout=40)), indent=2)
        )
