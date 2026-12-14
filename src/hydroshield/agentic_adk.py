"""Compatibility imports. New code uses hydroshield.agents.adk."""

from hydroshield.agents.adk import (
    AdkReplayResult,
    run_google_adk_replay,
)

__all__ = ["AdkReplayResult", "run_google_adk_replay"]
