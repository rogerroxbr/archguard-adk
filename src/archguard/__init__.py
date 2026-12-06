"""ArchGuard ADK package."""

import importlib
from typing import TYPE_CHECKING, Any

from archguard.config import ArchGuardSettings, get_settings
from archguard.schemas import PolicyContext, ProposalSpec

if TYPE_CHECKING:
    from archguard import agent

__all__ = [
    "ArchGuardSettings",
    "PolicyContext",
    "ProposalSpec",
    "agent",
    "get_settings",
]


def __getattr__(name: str) -> Any:
    if name == "agent":
        return importlib.import_module("archguard.agent")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
