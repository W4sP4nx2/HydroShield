"""A stand-in model for the tool-calling agents. It reads with every offered tool, then finishes with a given answer."""

import json
import re

FINAL = ("propose_action", "raise_concern")


def tool_reply(tools, answer):
    """The next tool calls as (name, arguments). `answer` is called with the final tool only when the agent may finish."""
    final = next((tool for tool in tools if tool["name"] in FINAL), None)
    if final is None:
        return [(tool["name"], {"query": "stale sensor rule"} if tool["name"].startswith("search_") else {}) for tool in tools]
    return [(final["name"], answer(final) if callable(answer) else answer)]


def team_reply(schema, packet, written=None):
    """What the planner, a specialist or the critic would say. None: this call is for another agent, such as the writer."""
    fields = schema["properties"]
    if "tasks" in fields:
        names = fields["tasks"]["items"]["properties"]["specialist"]["enum"]
        named = re.search(r"[A-Z]+-\d\d", packet["question"].upper())
        return {"tasks": [{"specialist": "cases", "query": named[0]} if named else {"specialist": names[0], "query": "stale sensor rule"}]}
    if "next_query" in fields:
        return {"keep": [item["number"] for item in packet["sections"]], "next_query": ""}
    if "verdict" in fields:
        return {"verdict": "SUPPORTED"}
    return written


def openrouter_json(body, written=None, tokens=10):
    """An OpenRouter reply to a request for JSON, for every agent that calls no tools."""
    answer = team_reply(body["response_format"]["json_schema"]["schema"], json.loads(body["messages"][1]["content"]), written)
    return {"model": body["model"], "usage": {"total_tokens": tokens, "cost": 0.0001},
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]}


def openrouter_tools(body, answer, tokens=10):
    """An OpenRouter reply with tool calls. The research team calls no tools, so it gets JSON."""
    if "tools" not in body:
        return openrouter_json(body, tokens=tokens)
    calls = tool_reply([tool["function"] for tool in body["tools"]], answer)
    return {"model": "test-model", "usage": {"total_tokens": tokens, "cost": 0.0001}, "choices": [{"finish_reason": "tool_calls", "message": {
        "role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{len(body['messages'])}_{number}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
            for number, (name, args) in enumerate(calls)]}}]}


def tool_results(body):
    """Everything the tools have told the model so far, from an OpenRouter request."""
    return [json.loads(item["content"]) for item in body["messages"] if item["role"] == "tool" and item["content"].startswith("{")]
