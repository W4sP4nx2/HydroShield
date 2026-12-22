"""The AI models that a person can pick for a Hydro answer, and what each one needs in a request.

The list is fixed here, so a browser can never name another model or send a question to another host.
Every OpenRouter entry had a zero-data-retention route with structured output on 22 December 2026:
https://openrouter.ai/api/v1/endpoints/zdr
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import Context, ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    provider: str  # Whose key it needs.
    context: int  # Tokens.
    route: str | None = None  # OpenRouter only: the one host that may serve it.
    reasons: bool = False  # It thinks before it answers, takes no temperature and needs more room for output.


CATALOG = (
    Model("anthropic/claude-sonnet-5.6", "Claude Sonnet 5.6", "OpenRouter", 1_000_000, "google-vertex", True),
    Model("anthropic/claude-haiku-5.5", "Claude Haiku 5.5", "OpenRouter", 1_000_000, "google-vertex", True),
    Model("openai/gpt-6.2-sol", "GPT-6.2 Sol", "OpenRouter", 1_050_000, "openai", True),
    Model("openai/gpt-4.1-mini", "GPT-4.1 mini", "OpenRouter", 1_047_576),
    Model("gemini-4-hydrogen", "Gemini 4 Hydrogen", "Gemini", 1_048_576),
    Model("gemini-3.8-flash", "Gemini 3.8 Flash", "Gemini", 1_048_576),
    Model("openai/gpt-oss-120b", "GPT-OSS 120B", "Groq", 131_072),
    Model("openai/gpt-oss-20b", "GPT-OSS 20B", "Groq", 131_072),
)
_picked: ContextVar[Model | None] = ContextVar("hydroshield_model", default=None)


def find(provider: str | None, model_id: str) -> Model | None:
    return next((item for item in CATALOG if (item.provider, item.id) == (provider, model_id)), None)


def picked(provider: str) -> Model | None:
    """The model chosen for this request, if it belongs to this provider."""
    model = _picked.get()
    return model if model and model.provider == provider else None


@contextmanager
def using(model: Model | None) -> Iterator[None]:
    token = _picked.set(model)
    try:
        yield
    finally:
        _picked.reset(token)


def carry(apart: Context) -> None:
    """Take the choice into a clean context. The answer and research teams run in one, so they inherit nothing else."""
    apart.run(_picked.set, _picked.get())


def listed() -> list[dict]:
    return [{"id": item.id, "name": item.name, "provider": item.provider, "context": item.context} for item in CATALOG]


class PickedModel:
    """A client's model: the one picked for this request, or else the one from its settings."""

    def __set_name__(self, owner: type, name: str) -> None:
        self._name = f"_{name}"

    def __get__(self, client: object, owner: type | None = None) -> str:
        if client is None:
            return self
        choice = picked(client.name)
        return choice.id if choice else getattr(client, self._name)

    def __set__(self, client: object, value: str) -> None:
        setattr(client, self._name, value)
