"""Unified Tool Registry combining built-in v1 tools + dynamic MCP tools behind PermissionGate."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from ..config import HALConfig
from ..memory.store import MemoryStore
from ..vision.camera import VisionSystem
from . import pc_control, web_search
from .chess_engine import HALChessEngine
from .mcp_client import MCPClientManager
from .permissions import PermissionGate, ToolTier
from .telemetry import TelemetryMonitor
from .timers import TimerManager

ToolFn = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class RegisteredTool:
    name: str
    description: str
    parameters: dict[str, Any]
    default_tier: ToolTier
    handler: ToolFn
    is_mcp: bool = False


class ToolRegistry:
    def __init__(
        self,
        config: HALConfig,
        permissions: PermissionGate,
        memory: MemoryStore,
        timers: TimerManager,
        telemetry: TelemetryMonitor,
        chess_engine: HALChessEngine,
        vision: VisionSystem,
        mcp_manager: MCPClientManager,
    ) -> None:
        self.config = config
        self.permissions = permissions
        self.memory = memory
        self.timers = timers
        self.telemetry = telemetry
        self.chess = chess_engine
        self.vision = vision
        self.mcp = mcp_manager
        self.last_tool_used: str = "NONE"
        self._builtin: dict[str, RegisteredTool] = {}
        self._register_builtins()

    def _register(self, tool: RegisteredTool) -> None:
        self._builtin[tool.name] = tool

    def _register_builtins(self) -> None:
        async def _telemetry_status(_: dict[str, Any]) -> dict[str, Any]:
            return {"ok": True, "summary": self.telemetry.latest.get("summary", {})}

        async def _timer_set(args: dict[str, Any]) -> dict[str, Any]:
            secs = int(args.get("seconds", 60))
            label = str(args.get("label", "Timer"))
            kind = str(args.get("kind", "timer"))
            return {"ok": True, "timer": self.timers.set_timer(secs, label=label, kind=kind)}

        async def _timer_list(_: dict[str, Any]) -> dict[str, Any]:
            return {"ok": True, "timers": self.timers.list_active()}

        async def _timer_cancel(args: dict[str, Any]) -> dict[str, Any]:
            ok = self.timers.cancel_timer(str(args.get("timer_id", "")))
            return {"ok": ok}

        async def _web_search(args: dict[str, Any]) -> dict[str, Any]:
            return await web_search.search_web(str(args.get("query", "")), self.config.search)

        async def _web_read(args: dict[str, Any]) -> dict[str, Any]:
            return await web_search.read_webpage(str(args.get("url", "")))

        async def _launch_app(args: dict[str, Any]) -> dict[str, Any]:
            return pc_control.launch_app(str(args.get("app", "")))

        async def _open_url(args: dict[str, Any]) -> dict[str, Any]:
            return pc_control.open_url(str(args.get("url", "")))

        async def _media_volume(args: dict[str, Any]) -> dict[str, Any]:
            return pc_control.media_volume(str(args.get("action", "mute")), int(args.get("steps", 3)))

        async def _close_window(args: dict[str, Any]) -> dict[str, Any]:
            return pc_control.close_window(str(args.get("process_name", "")))

        async def _memory_save(args: dict[str, Any]) -> dict[str, Any]:
            rec = self.memory.add_memory(
                content=str(args.get("content", "")),
                category=str(args.get("category", "fact")),
                importance=float(args.get("importance", 0.7)),
            )
            return {"ok": True, "memory": rec.to_dict()}

        async def _memory_recall(args: dict[str, Any]) -> dict[str, Any]:
            recs = self.memory.search_memories(str(args.get("query", "")), limit=6)
            return {"ok": True, "memories": [r.to_dict() for r in recs]}

        async def _chess_action(args: dict[str, Any]) -> dict[str, Any]:
            action = str(args.get("action", "status")).lower()
            if action == "new":
                return self.chess.reset(film_1968=False)
            if action == "film_1968":
                return self.chess.reset(film_1968=True)
            if action == "move":
                return self.chess.make_player_move(str(args.get("move", "")))
            return self.chess.state()

        self._register(
            RegisteredTool(
                name="telemetry_status",
                description="Read live system CPU, RAM, GPU, thermals, disk space, and HAL link telemetry.",
                parameters={"type": "object", "properties": {}},
                default_tier="safe",
                handler=_telemetry_status,
            )
        )
        self._register(
            RegisteredTool(
                name="timer_set",
                description="Set a timer or reminder for a duration in seconds.",
                parameters={
                    "type": "object",
                    "properties": {
                        "seconds": {"type": "integer", "description": "Duration in seconds"},
                        "label": {"type": "string", "description": "Short label for the timer"},
                        "kind": {"type": "string", "enum": ["timer", "reminder", "alarm"]},
                    },
                    "required": ["seconds"],
                },
                default_tier="safe",
                handler=_timer_set,
            )
        )
        self._register(
            RegisteredTool(
                name="timer_list",
                description="List all active timers and reminders.",
                parameters={"type": "object", "properties": {}},
                default_tier="safe",
                handler=_timer_list,
            )
        )
        self._register(
            RegisteredTool(
                name="timer_cancel",
                description="Cancel an active timer by ID.",
                parameters={
                    "type": "object",
                    "properties": {"timer_id": {"type": "string"}},
                    "required": ["timer_id"],
                },
                default_tier="safe",
                handler=_timer_cancel,
            )
        )
        self._register(
            RegisteredTool(
                name="web_search",
                description="Search the web via self-hosted SearXNG (with DuckDuckGo fallback).",
                parameters={
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
                default_tier="safe",
                handler=_web_search,
            )
        )
        self._register(
            RegisteredTool(
                name="web_read_page",
                description="Fetch and extract readable text content from a web URL.",
                parameters={
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
                default_tier="safe",
                handler=_web_read,
            )
        )
        self._register(
            RegisteredTool(
                name="launch_app",
                description="Launch a desktop application on Windows (allowlisted apps auto-run; others require confirmation).",
                parameters={
                    "type": "object",
                    "properties": {"app": {"type": "string", "description": "App name like notepad, calc, chrome, code"}},
                    "required": ["app"],
                },
                default_tier="safe",
                handler=_launch_app,
            )
        )
        self._register(
            RegisteredTool(
                name="open_url",
                description="Open a website URL in the user's default browser.",
                parameters={
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
                default_tier="safe",
                handler=_open_url,
            )
        )
        self._register(
            RegisteredTool(
                name="media_volume",
                description="Control Windows system volume or media playback.",
                parameters={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["up", "down", "mute", "play_pause", "next", "prev", "stop"]},
                        "steps": {"type": "integer", "default": 3},
                    },
                    "required": ["action"],
                },
                default_tier="safe",
                handler=_media_volume,
            )
        )
        self._register(
            RegisteredTool(
                name="close_window",
                description="Close a running application process (always requires explicit confirmation).",
                parameters={
                    "type": "object",
                    "properties": {"process_name": {"type": "string"}},
                    "required": ["process_name"],
                },
                default_tier="confirm",
                handler=_close_window,
            )
        )
        self._register(
            RegisteredTool(
                name="memory_save",
                description="Persist a new fact, preference, or note into HAL's portable SQLite Logic Memory.",
                parameters={
                    "type": "object",
                    "properties": {
                        "content": {"type": "string"},
                        "category": {"type": "string", "enum": ["fact", "preference", "summary", "note"]},
                    },
                    "required": ["content"],
                },
                default_tier="safe",
                handler=_memory_save,
            )
        )
        self._register(
            RegisteredTool(
                name="memory_recall",
                description="Semantically search HAL's persistent Logic Memory.",
                parameters={
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
                default_tier="safe",
                handler=_memory_recall,
            )
        )
        self._register(
            RegisteredTool(
                name="chess_action",
                description="Play chess with HAL (start new game, load 1968 film position, make a move in SAN/UCI, or inspect board).",
                parameters={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["new", "film_1968", "move", "status"]},
                        "move": {"type": "string", "description": "SAN or UCI move like e4, Nf3, e2e4"},
                    },
                    "required": ["action"],
                },
                default_tier="safe",
                handler=_chess_action,
            )
        )

    def openai_schemas(self) -> list[dict[str, Any]]:
        schemas: list[dict[str, Any]] = []
        for t in self._builtin.values():
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
            )
        for mt in self.mcp.list_tools():
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": mt.qualified_name,
                        "description": f"[MCP:{mt.server_name}] {mt.description}",
                        "parameters": mt.input_schema,
                    },
                }
            )
        return schemas

    async def execute(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.last_tool_used = name
        if name in self._builtin:
            tool = self._builtin[name]
            allowed, reason = await self.permissions.authorize(
                tool_name=name,
                arguments=arguments,
                default_tier=tool.default_tier,
                is_mcp=False,
            )
            if not allowed:
                return {"ok": False, "blocked": True, "reason": reason}
            return await tool.handler(arguments)

        # Dynamic MCP tool
        allowed, reason = await self.permissions.authorize(
            tool_name=name,
            arguments=arguments,
            default_tier=self.config.permissions.default_mcp_tier,
            is_mcp=True,
            reason=f"External MCP tool '{name}' requires confirmation.",
        )
        if not allowed:
            return {"ok": False, "blocked": True, "reason": reason}
        return await self.mcp.call_tool(name, arguments)

    def dump_tool_result(self, result: dict[str, Any]) -> str:
        return json.dumps(result, ensure_ascii=False)[:3500]
