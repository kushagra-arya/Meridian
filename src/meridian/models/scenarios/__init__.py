"""Conditional GDP research. No external services or default updates."""

from .contracts import Result, Spec, Unavailable
from .engine import Engine

__all__ = ["Engine", "Result", "Spec", "Unavailable"]
