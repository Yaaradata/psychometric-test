"""Deterministic pathway builder (ADR-0004, tech spec FR-40-43, 6.4-6.6)."""

from app.builder.core import BuildError, BuildResult, build, canonical
from app.builder.kb import KbView
from app.builder.rules import DEFAULT_RULES, RulesConfig

__all__ = [
    "DEFAULT_RULES",
    "BuildError",
    "BuildResult",
    "KbView",
    "RulesConfig",
    "build",
    "canonical",
]
