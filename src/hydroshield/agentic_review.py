"""Compatibility imports. New code uses hydroshield.agents.advisory."""

from hydroshield.agents.advisory import (
    ALLOWED_ADVISORY_DECISIONS,
    API_KEY_ENVIRONMENT_VARIABLE,
    AUTHORITY_BOUNDARY,
    EQUATION_SUMMARY_KEYS,
    FORBIDDEN_PACKET_KEYS,
    PACKET_KEYS,
    PACKET_SCHEMA_VERSION,
    RESPONSE_KEYS,
    AdvisoryReview,
    GeminiReviewConfig,
    build_advisory_packet,
    gemini_environment_status,
    review_with_gemini,
)

__all__ = [
    "API_KEY_ENVIRONMENT_VARIABLE",
    "PACKET_SCHEMA_VERSION",
    "ALLOWED_ADVISORY_DECISIONS",
    "FORBIDDEN_PACKET_KEYS",
    "PACKET_KEYS",
    "RESPONSE_KEYS",
    "EQUATION_SUMMARY_KEYS",
    "AUTHORITY_BOUNDARY",
    "GeminiReviewConfig",
    "AdvisoryReview",
    "gemini_environment_status",
    "build_advisory_packet",
    "review_with_gemini",
]
