"""A stand-in model for the tool-calling agents. It reads with every offered tool, then finishes with a given answer."""

import json

FINAL = ("propose_action", "raise_concern")


def tool_reply(tools, answer):
    """The next tool calls as (name, arguments). `answer` is called with the final tool only when the agent may finish."""
    final = next((tool for tool in tools if tool["name"] in FINAL), None)
    if final is None:
        return [(tool["name"], {"query": "stale sensor rule"} if tool["name"] == "search_scenarios" else {}) for tool in tools]
    return [(final["name"], answer(final) if callable(answer) else answer)]


def openrouter_tools(body, answer, tokens=10):
    """An OpenRouter reply with tool calls."""
    calls = tool_reply([tool["function"] for tool in body["tools"]], answer)
    return {"model": "test-model", "usage": {"total_tokens": tokens, "cost": 0.0001}, "choices": [{"finish_reason": "tool_calls", "message": {
        "role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{len(body['messages'])}_{number}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
            for number, (name, args) in enumerate(calls)]}}]}


def tool_results(body):
    """Everything the tools have told the model so far, from an OpenRouter request."""
    return [json.loads(item["content"]) for item in body["messages"] if item["role"] == "tool" and item["content"].startswith("{")]
