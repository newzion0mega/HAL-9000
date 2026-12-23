"""Active Connected Client Device Registry (phone/tablet/desktop sensors, cameras & mics)."""
from __future__ import annotations

import time
from typing import Any


class ClientDeviceRegistry:
    """Tracks live hardware & sensor telemetry reported by connected browser/mobile clients."""

    def __init__(self, ttl_seconds: float = 35.0) -> None:
        self._ttl = ttl_seconds
        self._devices: dict[str, dict[str, Any]] = {}

    def update(self, client_id: str, data: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        entry = {
            "client_id": client_id,
            "last_seen": now,
            "device_name": str(data.get("device_name") or "Unknown Device"),
            "platform": str(data.get("platform") or "Web"),
            "is_mobile": bool(data.get("is_mobile", False)),
            "secure_context": bool(data.get("secure_context", False)),
            "cameras": list(data.get("cameras") or []),
            "mics": list(data.get("mics") or []),
            "speakers": list(data.get("speakers") or []),
            "camera_live": bool(data.get("camera_live", False)),
            "screen_share_live": bool(data.get("screen_share_live", False)),
            "active_camera_label": str(data.get("active_camera_label") or ""),
            "facing_mode": str(data.get("facing_mode") or "user"),
            "client_presence": bool(data.get("client_presence", False)),
            "mic_permission": str(data.get("mic_permission") or "prompt"),
            "cam_permission": str(data.get("cam_permission") or "prompt"),
            "mic_active": bool(data.get("mic_active", False)),
            "mic_level_pct": round(float(data.get("mic_level_pct") or 0.0), 1),
            "battery": data.get("battery") or {},
            "network": data.get("network") or {},
            "orientation": data.get("orientation") or {},
            "motion": data.get("motion") or {},
            "geolocation": data.get("geolocation") or {},
            "screen": data.get("screen") or {},
            "pip_active": bool(data.get("pip_active", False)),
        }
        self._devices[client_id] = entry
        self._prune(now)
        return entry

    def remove(self, client_id: str) -> None:
        self._devices.pop(client_id, None)

    def _prune(self, now: float | None = None) -> None:
        t = now or time.time()
        stale = [cid for cid, d in self._devices.items() if (t - float(d.get("last_seen", 0))) > self._ttl]
        for cid in stale:
            self._devices.pop(cid, None)

    def list_devices(self) -> list[dict[str, Any]]:
        self._prune()
        # Most recently active (and prefer mobile/active-camera device first)
        return sorted(
            self._devices.values(),
            key=lambda d: (bool(d.get("camera_live")), bool(d.get("is_mobile")), float(d.get("last_seen", 0))),
            reverse=True,
        )

    def primary(self) -> dict[str, Any] | None:
        devs = self.list_devices()
        return devs[0] if devs else None

    def summary(self) -> dict[str, Any]:
        devs = self.list_devices()
        primary = devs[0] if devs else None
        total_cams = sum(len(d.get("cameras") or []) for d in devs)
        total_mics = sum(len(d.get("mics") or []) for d in devs)
        any_cam_live = any(bool(d.get("camera_live")) for d in devs)
        return {
            "connected_count": len(devs),
            "total_cameras": total_cams,
            "total_mics": total_mics,
            "any_camera_live": any_cam_live,
            "primary": primary,
            "devices": devs,
        }
