"""Compatibility imports. New code uses hydroshield.agents.langchain."""

from hydroshield.agents.langchain import (
    build_research_runnable,
    langchain_available,
)

__all__ = ["langchain_available", "build_research_runnable"]
