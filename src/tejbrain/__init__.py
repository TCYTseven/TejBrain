"""TejBrain: long-term memory and session context for AI agents, on Supabase."""

from tejbrain.client import AsyncTejBrain, TejBrain, TejBrainError
from tejbrain.config import Settings

__all__ = ["AsyncTejBrain", "Settings", "TejBrain", "TejBrainError"]
__version__ = "0.1.0"
