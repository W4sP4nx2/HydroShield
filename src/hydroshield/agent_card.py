"""The A2A 1.0 agent card as a strict model. Every HydroShield service builds its card through this."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class CardModel(BaseModel):
    """Optional A2A fields are listed below, so any other field is an error."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class AgentInterface(CardModel):
    url: str = Field(pattern=r"^https?://\S+$")
    protocolBinding: Literal["HTTP+JSON"]
    protocolVersion: Literal["1.0"]


class AgentCapabilities(CardModel):
    streaming: Literal[False] = False
    pushNotifications: Literal[False] = False
    extendedAgentCard: Literal[False] = False


class AgentSkill(CardModel):
    id: str = Field(min_length=1, max_length=60, pattern=r"^[a-z][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=300)
    tags: list[str] = Field(min_length=1)
    examples: list[str] | None = None


class AgentCard(CardModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=300)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    supportedInterfaces: list[AgentInterface] = Field(min_length=1)
    capabilities: AgentCapabilities
    defaultInputModes: list[str] = Field(min_length=1)
    defaultOutputModes: list[str] = Field(min_length=1)
    skills: list[AgentSkill] = Field(min_length=1)
    securitySchemes: dict[str, dict[str, Any]] | None = None
    securityRequirements: list[dict[str, Any]] | None = None


def checked_card(card: dict[str, Any]) -> dict[str, Any]:
    """Validate a card before it is published, and return the same fields."""
    return AgentCard.model_validate(card).model_dump(mode="json", exclude_unset=True)
