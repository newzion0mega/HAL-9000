"""Smart Home (Home Assistant) v2 Plugin Slot — inactive in v1."""
from __future__ import annotations

from ...config import SmartHomePluginConfig
from .base import HALPluginSlot


class SmartHomePluginSlot(HALPluginSlot):
    name = "smart_home"

    def __init__(self, config: SmartHomePluginConfig) -> None:
        super().__init__(enabled=config.enabled)
        self.config = config

    async def activate(self) -> None:
        # Intentionally a no-op while disabled in v1.
        if not self.enabled:
            return

    async def deactivate(self) -> None:
        return
