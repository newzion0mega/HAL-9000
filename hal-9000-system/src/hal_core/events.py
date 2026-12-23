"""Async internal event bus powering HAL core <-> WebSocket UI synchronization."""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable


@dataclass(slots=True)
class HALEvent:
    type: str
    payload: dict[str, Any]
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "payload": self.payload,
            "timestamp": self.timestamp,
        }


EventHandler = Callable[[HALEvent], Awaitable[None]]


class EventBus:
    def __init__(self, history_limit: int = 200) -> None:
        self._queues: set[asyncio.Queue[HALEvent]] = set()
        self._handlers: dict[str, list[EventHandler]] = {}
        self._history: deque[HALEvent] = deque(maxlen=history_limit)

    def subscribe_queue(self, maxsize: int = 256) -> asyncio.Queue[HALEvent]:
        q: asyncio.Queue[HALEvent] = asyncio.Queue(maxsize=maxsize)
        self._queues.add(q)
        return q

    def unsubscribe_queue(self, q: asyncio.Queue[HALEvent]) -> None:
        self._queues.discard(q)

    def on(self, event_type: str, handler: EventHandler) -> None:
        self._handlers.setdefault(event_type, []).append(handler)

    @property
    def history(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self._history]

    async def emit(self, event_type: str, payload: dict[str, Any]) -> HALEvent:
        ev = HALEvent(type=event_type, payload=payload)
        self._history.append(ev)

        for q in list(self._queues):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass

        handlers = list(self._handlers.get(event_type, [])) + list(self._handlers.get("*", []))
        for h in handlers:
            try:
                await h(ev)
            except Exception:
                # Never allow a listener error to stall HAL's event loop.
                pass
        return ev
