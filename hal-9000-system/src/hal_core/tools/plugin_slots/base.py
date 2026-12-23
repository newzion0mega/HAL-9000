"""v2 Plugin Slot Base Interface (strictly disabled by default until explicitly enabled)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class HALPluginSlot(ABC):
    name: str = "base"
    version: str = "2.0-slot"

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "active": False,
            "note": "Scaffolded v2 plugin slot (disabled in v1 to prevent conflicts).",
        }

    @abstractmethod
    async def activate(self) -> None:
        ...

    @abstractmethod
    async def deactivate(self) -> None:
        ...
