"""MCP Client Manager: connects any external stdio or SSE MCP server declared in hal.config.yaml."""
from __future__ import annotations

from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any

from ..config import MCPServerConfig


@dataclass
class MCPToolDescriptor:
    server_name: str
    tool_name: str
    qualified_name: str
    description: str
    input_schema: dict[str, Any]


class MCPClientManager:
    def __init__(self, server_configs: list[MCPServerConfig]) -> None:
        self._configs = server_configs
        self._stack = AsyncExitStack()
        self._sessions: dict[str, Any] = {}
        self._tools: dict[str, MCPToolDescriptor] = {}
        self._errors: dict[str, str] = {}

    async def start(self) -> None:
        for cfg in self._configs:
            if not cfg.enabled:
                continue
            await self.connect_server(cfg)

    async def connect_server(self, cfg: MCPServerConfig) -> bool:
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client

            if cfg.transport == "stdio":
                params = StdioServerParameters(
                    command=cfg.command,
                    args=cfg.args,
                    env=cfg.env or None,
                )
                read_s, write_s = await self._stack.enter_async_context(stdio_client(params))
            else:
                from mcp.client.sse import sse_client

                read_s, write_s = await self._stack.enter_async_context(sse_client(cfg.url))

            session = await self._stack.enter_async_context(ClientSession(read_s, write_s))
            await session.initialize()
            self._sessions[cfg.name] = session

            listed = await session.list_tools()
            for tool in listed.tools:
                qname = f"mcp_{cfg.name}_{tool.name}"
                self._tools[qname] = MCPToolDescriptor(
                    server_name=cfg.name,
                    tool_name=tool.name,
                    qualified_name=qname,
                    description=tool.description or f"MCP tool {tool.name} on {cfg.name}",
                    input_schema=getattr(tool, "inputSchema", None) or {"type": "object", "properties": {}},
                )
            self._errors.pop(cfg.name, None)
            return True
        except Exception as exc:
            self._errors[cfg.name] = str(exc)
            return False

    def list_tools(self) -> list[MCPToolDescriptor]:
        return list(self._tools.values())

    def status(self) -> dict[str, Any]:
        return {
            "connected_servers": list(self._sessions.keys()),
            "tool_count": len(self._tools),
            "errors": dict(self._errors),
        }

    async def call_tool(self, qualified_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        desc = self._tools.get(qualified_name)
        if not desc:
            return {"ok": False, "error": f"Unknown MCP tool: {qualified_name}"}
        session = self._sessions.get(desc.server_name)
        if not session:
            return {"ok": False, "error": f"MCP server '{desc.server_name}' is not connected"}
        try:
            result = await session.call_tool(desc.tool_name, arguments)
            chunks = []
            for item in getattr(result, "content", []) or []:
                text = getattr(item, "text", None)
                chunks.append(text if text is not None else str(item))
            return {"ok": True, "server": desc.server_name, "output": "\n".join(chunks)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def stop(self) -> None:
        await self._stack.aclose()
        self._sessions.clear()
        self._tools.clear()
