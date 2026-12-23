"""HAL 9000 Tools & Capabilities package."""
from .chess_engine import HALChessEngine
from .mcp_client import MCPClientManager
from .permissions import PermissionGate, ToolTier
from .registry import ToolRegistry
from .telemetry import TelemetryMonitor
from .timers import TimerManager

__all__ = [
    "PermissionGate",
    "ToolTier",
    "TelemetryMonitor",
    "TimerManager",
    "HALChessEngine",
    "MCPClientManager",
    "ToolRegistry",
]
