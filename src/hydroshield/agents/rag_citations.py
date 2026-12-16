"""Offline LangChain and LangGraph RAG citation test runner for research UI."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any, Literal, TypedDict

import httpx
from pydantic import BaseModel, ConfigDict, Field


class AgentBriefOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brief_text: str = Field(min_length=1, max_length=4_000)
    cited_ids: list[str] = Field(default_factory=list, max_length=20)


class _GraphState(TypedDict, total=False):
    query_text: str
    basin_id: str
    jurisdiction: str
    case_time_utc: str
    language: str
    excerpts: list[dict[str, Any]]
    brief_text: str
    cited_ids: list[str]
    rejected_citations: list[str]
    status: str
    trace: list[str]


def _call_ollama(prompt: str, model: str, url: str) -> AgentBriefOutput:
    request_body = {
        "model": model,
        "stream": False,
        "format": AgentBriefOutput.model_json_schema(),
        "options": {"temperature": 0.0, "num_ctx": 2048},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Answer using only the supplied excerpts. "
                    "Set cited_ids to the exact chunk_id values used. Return JSON only."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    }
    with httpx.Client(timeout=30.0) as client:
        response = client.post(url, json=request_body)
        response.raise_for_status()
    return AgentBriefOutput.model_validate_json(response.json()["message"]["content"])


def _call_openrouter(prompt: str, model: str) -> AgentBriefOutput:
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not set in the environment")
    request_body = {
        "model": model,
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Answer using only the supplied excerpts. "
                    'Return JSON with keys "brief_text" (string) and "cited_ids" (list of exact chunk_id strings).'
                ),
            },
            {"role": "user", "content": prompt},
        ],
    }
    with httpx.Client(timeout=30.0) as client:
        response = client.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=request_body,
        )
        response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return AgentBriefOutput.model_validate_json(content)


def _draft_from_excerpts(
    query_text: str,
    language: str,
    excerpts: list[dict[str, Any]],
    llm_provider: Literal["none", "ollama", "openrouter"],
    ollama_url: str,
    ollama_model: str,
    openrouter_model: str,
) -> AgentBriefOutput:
    if not excerpts:
        return AgentBriefOutput(
            brief_text="No scoped procedure excerpts matched the query.",
            cited_ids=[],
        )
    if llm_provider == "none":
        top = excerpts[0]
        return AgentBriefOutput(
            brief_text=f"[{top['chunk_id']}] {top['text']}",
            cited_ids=[top["chunk_id"]],
        )
    prompt = json.dumps(
        {"query_text": query_text, "language": language, "excerpts": excerpts},
        ensure_ascii=False,
    )
    if llm_provider == "ollama":
        return _call_ollama(prompt, ollama_model, ollama_url)
    return _call_openrouter(prompt, openrouter_model)


def _verify_citations(
    excerpts: list[dict[str, Any]],
    draft: AgentBriefOutput,
) -> tuple[list[str], list[str], str]:
    allowed = {item["chunk_id"] for item in excerpts}
    valid = [cid for cid in draft.cited_ids if cid in allowed]
    rejected = [cid for cid in draft.cited_ids if cid not in allowed]
    if not excerpts:
        return [], rejected, "no_evidence"
    if rejected or not valid:
        return valid, rejected, "citation_rejected_fallback"
    return valid, [], "cited_brief"


def run_rag_citation_test(
    *,
    engine: Literal["langchain", "langgraph"],
    query_text: str,
    basin_id: str,
    jurisdiction: str,
    case_time_utc: str,
    language: str,
    retrieve_fn: Callable[[], list[dict[str, Any]]],
    llm_provider: Literal["none", "ollama", "openrouter"] = "none",
    ollama_url: str = "http://127.0.0.1:11434/api/chat",
    ollama_model: str = "qwen2.5:1.5b",
    openrouter_model: str = "openai/gpt-4.1-mini",
) -> dict[str, Any]:
    """Run an offline LangChain or LangGraph cited-brief test and return trace + citations."""

    def step_retrieve(state: _GraphState) -> _GraphState:
        excerpts = retrieve_fn()
        return {**state, "excerpts": excerpts, "trace": [*state.get("trace", []), "retrieve"]}

    def step_draft(state: _GraphState) -> _GraphState:
        excerpts = state.get("excerpts", [])
        draft = _draft_from_excerpts(
            query_text,
            language,
            excerpts,
            llm_provider,
            ollama_url,
            ollama_model,
            openrouter_model,
        )
        return {
            **state,
            "brief_text": draft.brief_text,
            "cited_ids": draft.cited_ids,
            "trace": [*state.get("trace", []), f"draft:{llm_provider}"],
        }

    def step_verify(state: _GraphState) -> _GraphState:
        excerpts = state.get("excerpts", [])
        draft = AgentBriefOutput(
            brief_text=state.get("brief_text", ""),
            cited_ids=state.get("cited_ids", []),
        )
        valid, rejected, status = _verify_citations(excerpts, draft)
        brief_text = state.get("brief_text", "")
        if status == "citation_rejected_fallback" and excerpts:
            brief_text = excerpts[0]["text"]
        return {
            **state,
            "brief_text": brief_text,
            "cited_ids": valid,
            "rejected_citations": rejected,
            "status": status,
            "trace": [*state.get("trace", []), "verify_citations"],
        }

    initial: _GraphState = {
        "query_text": query_text,
        "basin_id": basin_id,
        "jurisdiction": jurisdiction,
        "case_time_utc": case_time_utc,
        "language": language,
        "trace": [],
    }

    if engine == "langchain":
        try:
            from langchain_core.runnables import RunnableLambda
        except ImportError as exc:
            raise RuntimeError(
                "Install backend/requirements-agent-research.txt to test LangChain"
            ) from exc
        chain = (
            RunnableLambda(step_retrieve)
            | RunnableLambda(step_draft)
            | RunnableLambda(step_verify)
        )
        final_state = chain.invoke(initial)
    else:
        try:
            from langgraph.graph import END, START, StateGraph
        except ImportError as exc:
            raise RuntimeError(
                "Install backend/requirements-agent-research.txt to test LangGraph"
            ) from exc
        builder = StateGraph(_GraphState)
        builder.add_node("retrieve", step_retrieve)
        builder.add_node("draft", step_draft)
        builder.add_node("verify", step_verify)
        builder.add_edge(START, "retrieve")
        builder.add_edge("retrieve", "draft")
        builder.add_edge("draft", "verify")
        builder.add_edge("verify", END)
        final_state = builder.compile().invoke(initial)

    return {
        "engine": engine,
        "llm_provider": llm_provider,
        "status": final_state.get("status"),
        "brief_text": final_state.get("brief_text"),
        "cited_ids": final_state.get("cited_ids", []),
        "rejected_citations": final_state.get("rejected_citations", []),
        "trace": final_state.get("trace", []),
        "excerpts": final_state.get("excerpts", []),
    }
