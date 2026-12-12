"""Local, fail-closed translation into the structured statistical request."""

from nbatools.interpretation.language import Clarification, Unsupported
from nbatools.interpretation.players import interpret, translate

__all__ = ["Clarification", "Unsupported", "interpret", "translate"]
