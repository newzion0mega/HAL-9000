"""Persistent Timers, Reminders, Alarms, and Proactive Daily Briefing Scheduler."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from ..config import HALConfig
from ..events import EventBus
from ..memory.store import MemoryStore


class TimerManager:
    def __init__(
        self,
        config: HALConfig,
        memory: MemoryStore,
        event_bus: EventBus,
        on_proactive_announce: Callable[[str], Awaitable[None]],
    ) -> None:
        self.config = config
        self.memory = memory
        self.event_bus = event_bus
        self._on_announce = on_proactive_announce
        self._task: asyncio.Task[None] | None = None
        self._last_briefing_date: str = ""

    def set_timer(self, seconds: int, label: str = "Timer", kind: str = "timer") -> dict[str, Any]:
        timer_id = f"TMR-{uuid.uuid4().hex[:6].upper()}"
        trigger = datetime.now(timezone.utc) + timedelta(seconds=max(1, int(seconds)))
        self.memory.save_timer(timer_id, label.strip() or "Timer", kind, trigger.isoformat(), "active")
        return {
            "id": timer_id,
            "label": label.strip() or "Timer",
            "kind": kind,
            "seconds": int(seconds),
            "trigger_at": trigger.isoformat(),
        }

    def list_active(self) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        rows = self.memory.list_timers(status="active")
        for r in rows:
            try:
                dt = datetime.fromisoformat(r["trigger_at"])
                r["remaining_seconds"] = max(0, int((dt - now).total_seconds()))
            except Exception:
                r["remaining_seconds"] = 0
        return rows

    def cancel_timer(self, timer_id: str) -> bool:
        return self.memory.update_timer_status(timer_id, "cancelled")

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return

        async def _loop() -> None:
            while True:
                try:
                    now_utc = datetime.now(timezone.utc)
                    for t in self.memory.list_timers(status="active"):
                        try:
                            trigger = datetime.fromisoformat(t["trigger_at"])
                        except Exception:
                            continue
                        if now_utc >= trigger:
                            self.memory.update_timer_status(t["id"], "fired")
                            msg = f"{self.config.user.name}, your {t['kind']} '{t['label']}' has elapsed."
                            await self.event_bus.emit(
                                "alert.triggered",
                                {
                                    "code": "TIMER_ELAPSED",
                                    "severity": "info",
                                    "message": msg,
                                    "timer_id": t["id"],
                                },
                            )
                            await self._on_announce(msg)

                    # Daily Briefing check (local wall clock HH:MM)
                    if self.config.user.daily_briefing_enabled:
                        local_now = datetime.now()
                        today_key = local_now.strftime("%Y-%m-%d")
                        hhmm = local_now.strftime("%H:%M")
                        if hhmm == self.config.user.daily_briefing_time and self._last_briefing_date != today_key:
                            self._last_briefing_date = today_key
                            active_count = len(self.memory.list_timers(status="active"))
                            brief = (
                                f"Good morning, {self.config.user.name}. It is {hhmm}. "
                                f"All local circuits are nominal, and you have {active_count} active scheduled items."
                            )
                            await self.event_bus.emit(
                                "alert.triggered",
                                {"code": "DAILY_BRIEFING", "severity": "info", "message": brief},
                            )
                            await self._on_announce(brief)
                except Exception:
                    pass
                await asyncio.sleep(1.0)

        self._task = asyncio.create_task(_loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
