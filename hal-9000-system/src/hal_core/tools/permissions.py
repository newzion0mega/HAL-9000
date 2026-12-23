"""Tiered Permission Gate for HAL 9000.

Enforces SAFE / CONFIRM / DENIED across ALL personality modes (including Max Fidelity & Story Arc).
"""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from ..config import PermissionsConfig
from ..events import EventBus

ToolTier = Literal["safe", "confirm", "denied"]


@dataclass
class PendingConfirmation:
    request_id: str
    tool_name: str
    arguments: dict[str, Any]
    reason: str
    future: asyncio.Future[bool]

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "reason": self.reason,
        }


class PermissionGate:
    def __init__(self, config: PermissionsConfig, event_bus: EventBus) -> None:
        self.config = config
        self.event_bus = event_bus
        self._pending: dict[str, PendingConfirmation] = {}

    def resolve_tier(self, tool_name: str, default_tier: ToolTier = "confirm", is_mcp: bool = False) -> ToolTier:
        if tool_name in self.config.overrides:
            return self.config.overrides[tool_name]
        if is_mcp:
            return self.config.default_mcp_tier
        return default_tier

    def pending_list(self) -> list[dict[str, Any]]:
        return [p.to_dict() for p in self._pending.values()]

    async def authorize(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        default_tier: ToolTier = "confirm",
        is_mcp: bool = False,
        reason: str = "",
        timeout_seconds: float = 60.0,
    ) -> tuple[bool, str]:
        tier = self.resolve_tier(tool_name, default_tier=default_tier, is_mcp=is_mcp)

        # Extra allowlist guard for launch_app
        if tool_name == "launch_app" and tier == "safe":
            app_name = str(arguments.get("app", "")).strip().lower()
            if app_name not in {a.lower() for a in self.config.safe_apps}:
                tier = "confirm"
                reason = reason or f"Application '{app_name}' is not in the safe_apps allowlist."

        if tier == "denied":
            return False, f"Tool '{tool_name}' is blocked by HAL permission policy (DENIED)."
        if tier == "safe":
            return True, "authorized"

        # CONFIRM tier: pause and ask the user via UI dialog or voice confirmation
        req_id = f"CNF-{uuid.uuid4().hex[:8].upper()}"
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[bool] = loop.create_future()
        pending = PendingConfirmation(
            request_id=req_id,
            tool_name=tool_name,
            arguments=arguments,
            reason=reason or f"Action '{tool_name}' requires explicit confirmation.",
            future=fut,
        )
        self._pending[req_id] = pending
        await self.event_bus.emit("tool.confirm_request", pending.to_dict())

        try:
            approved = await asyncio.wait_for(fut, timeout=timeout_seconds)
            return (True, "confirmed") if approved else (False, f"User denied '{tool_name}'.")
        except asyncio.TimeoutError:
            return False, f"Confirmation for '{tool_name}' timed out."
        finally:
            self._pending.pop(req_id, None)

    async def resolve_confirmation(self, request_id: str, approved: bool) -> bool:
        pending = self._pending.get(request_id)
        if not pending or pending.future.done():
            return False
        pending.future.set_result(bool(approved))
        await self.event_bus.emit(
            "tool.confirm_resolved",
            {"request_id": request_id, "tool_name": pending.tool_name, "approved": bool(approved)},
        )
        return True

    async def cancel_all(self) -> int:
        count = 0
        for req_id, pending in list(self._pending.items()):
            if not pending.future.done():
                pending.future.set_result(False)
                count += 1
            self._pending.pop(req_id, None)
        return count
