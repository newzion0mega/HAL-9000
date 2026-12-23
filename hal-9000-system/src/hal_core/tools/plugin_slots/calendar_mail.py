"""Calendar & Email v2 Plugin Slot — inactive in v1."""
from __future__ import annotations

from ...config import CalendarMailPluginConfig
from .base import HALPluginSlot


class CalendarMailPluginSlot(HALPluginSlot):
    name = "calendar_mail"

    def __init__(self, config: CalendarMailPluginConfig) -> None:
        super().__init__(enabled=config.enabled)
        self.config = config

    async def activate(self) -> None:
        # Intentionally a no-op while disabled in v1.
        if not self.enabled:
            return

    async def deactivate(self) -> None:
        return
