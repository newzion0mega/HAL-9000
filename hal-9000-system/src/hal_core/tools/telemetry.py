"""Real-time system & HAL subsystem telemetry mapped to the 12 Discovery One console screens."""
from __future__ import annotations

import asyncio
import platform
import shutil
import subprocess
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable

import psutil

from ..config import HALConfig
from ..events import EventBus


def _query_nvidia_smi() -> tuple[float | None, float | None, float | None, float | None]:
    """Returns (gpu_util_pct, gpu_temp_c, vram_used_mb, vram_total_mb) or Nones."""
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            timeout=2.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).decode("utf-8", errors="ignore").strip()
        first = out.splitlines()[0]
        parts = [float(x.strip()) for x in first.split(",")]
        return parts[0], parts[1], parts[2], parts[3]
    except Exception:
        return None, None, None, None


class TelemetryMonitor:
    def __init__(
        self,
        config: HALConfig,
        event_bus: EventBus,
        extra_provider: Callable[[], dict[str, Any]],
    ) -> None:
        self.config = config
        self.event_bus = event_bus
        self._extra_provider = extra_provider
        self._started_at = time.time()
        self._last_net = psutil.net_io_counters()
        self._last_net_ts = time.time()
        self._cpu_history: deque[float] = deque(maxlen=24)
        self._gpu_history: deque[float] = deque(maxlen=24)
        self._alerts: deque[dict[str, Any]] = deque(maxlen=30)
        self._last_alert_cooldown: dict[str, float] = {}
        self._latest: dict[str, Any] = {}
        self._task: asyncio.Task[None] | None = None

    @property
    def latest(self) -> dict[str, Any]:
        return self._latest

    def _record_alert(self, code: str, severity: str, message: str) -> dict[str, Any] | None:
        now = time.time()
        if now - self._last_alert_cooldown.get(code, 0.0) < 120.0:
            return None
        self._last_alert_cooldown[code] = now
        alert = {
            "code": code,
            "severity": severity,
            "message": message,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self._alerts.appendleft(alert)
        return alert

    def collect_sync(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        cpu_pct = round(psutil.cpu_percent(interval=None), 1)
        vm = psutil.virtual_memory()
        ram_pct = round(vm.percent, 1)
        ram_used_gb = round(vm.used / (1024**3), 2)
        ram_total_gb = round(vm.total / (1024**3), 2)

        disk_root = str(self.config.resolve_path(".").anchor or "/")
        du = shutil.disk_usage(disk_root)
        disk_free_gb = round(du.free / (1024**3), 1)
        disk_used_pct = round((du.used / max(1, du.total)) * 100.0, 1)

        net_now = psutil.net_io_counters()
        now = time.time()
        dt = max(0.1, now - self._last_net_ts)
        net_rx_kbps = round((net_now.bytes_recv - self._last_net.bytes_recv) / 1024.0 / dt, 1)
        net_tx_kbps = round((net_now.bytes_sent - self._last_net.bytes_sent) / 1024.0 / dt, 1)
        self._last_net = net_now
        self._last_net_ts = now

        gpu_pct, gpu_temp, vram_used, vram_total = _query_nvidia_smi()
        battery = psutil.sensors_battery()
        batt_pct = round(battery.percent, 0) if battery else None
        batt_plugged = battery.power_plugged if battery else True

        self._cpu_history.append(cpu_pct)
        self._gpu_history.append(gpu_pct if gpu_pct is not None else 0.0)

        new_alerts: list[dict[str, Any]] = []
        if gpu_temp is not None and gpu_temp >= self.config.telemetry.gpu_temp_alert_c:
            a = self._record_alert(
                "THERMAL_GPU",
                "critical",
                f"GPU thermal threshold exceeded: {gpu_temp:.0f}°C.",
            )
            if a:
                new_alerts.append(a)
        if disk_free_gb <= self.config.telemetry.disk_free_alert_gb:
            a = self._record_alert(
                "STORAGE_LOW",
                "warning",
                f"Primary storage low: {disk_free_gb} GB remaining.",
            )
            if a:
                new_alerts.append(a)

        extra = self._extra_provider()
        llm = extra.get("llm", {})
        persona = extra.get("persona", {})
        mem = extra.get("memory", {})
        vision = extra.get("vision", {})
        timers = extra.get("timers", [])
        services = extra.get("services", {})
        nav = extra.get("nav", {})
        chess = extra.get("chess", {})
        clients = extra.get("clients", {})
        p_dev = clients.get("primary") or {}
        p_batt = p_dev.get("battery") or {}
        p_net = p_dev.get("network") or {}
        p_ori = p_dev.get("orientation") or {}
        p_mot = p_dev.get("motion") or {}
        p_geo = p_dev.get("geolocation") or {}

        client_cam_live = bool(clients.get("any_camera_live"))
        client_scr_live = bool(p_dev.get("screen_share_live"))
        host_cam_live = bool(vision.get("watching"))
        cam_status_str = (
            f"CLIENT LIVE ({p_dev.get('facing_mode', 'user').upper()})"
            if client_cam_live
            else ("HOST LIVE" if host_cam_live else "DISENGAGED (KILLED)")
        )
        if client_scr_live:
            cam_status_str += " + SCREEN LIVE"

        ori_str = (
            f"HDG:{p_ori.get('alpha', 0):.0f}° P:{p_ori.get('beta', 0):.0f}° R:{p_ori.get('gamma', 0):.0f}°"
            if p_ori.get("alpha") is not None
            else "GYRO: STANDBY"
        )
        mot_str = (
            f"ACCEL: {p_mot.get('magnitude', 0):.2f} M/S²"
            if p_mot.get("magnitude") is not None
            else "MOTION: STANDBY"
        )
        geo_str = (
            f"GPS: {p_geo.get('lat', 0):.4f}, {p_geo.get('lon', 0):.4f}"
            if p_geo.get("lat") is not None
            else f"TURNS: {nav.get('turns', 0)}"
        )
        dev_batt_str = (
            f"DEV BATT: {int(p_batt['level_pct'])}% ({'CHG' if p_batt.get('charging') else 'BAT'})"
            if p_batt.get("level_pct") is not None
            else f"CORES: {psutil.cpu_count(logical=True)} LOGICAL"
        )
        client_net_str = (
            f"CLIENT: {clients.get('connected_count', 0)} ({str(p_net.get('effective_type', 'LAN')).upper()} {p_net.get('downlink_mbps', '--')}MBPS)"
            if clients.get("connected_count", 0) > 0
            else f"NET RX: {net_rx_kbps} KB/S | TX: {net_tx_kbps} KB/S"
        )

        uptime_s = int(now - self._started_at)
        hrs, rem = divmod(uptime_s, 3600)
        mins, secs = divmod(rem, 60)

        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "summary": {
                "cpu_percent": cpu_pct,
                "ram_percent": ram_pct,
                "gpu_percent": gpu_pct,
                "gpu_temp_c": gpu_temp,
                "disk_free_gb": disk_free_gb,
                "llm_route": llm.get("effective_backend", "degraded"),
                "active_timers": len(timers),
            },
            "client_devices": clients,
            # Exact 12 Discovery One console screens mapped to real host + connected device data
            "screens": {
                "COM": {
                    "callsign": "COM: 90 - 01",
                    "title": "COMMUNICATIONS",
                    "lines": [
                        f"LINK: {'ONLINE' if llm.get('hosted_online') else 'OFFLINE'} ({llm.get('effective_backend', 'DEGRADED').upper()})",
                        f"HOST: {llm.get('hosted_base_url', 'UNSET')}",
                        f"PING: {llm.get('hosted_latency_ms') if llm.get('hosted_latency_ms') is not None else '--'} MS",
                        client_net_str,
                    ],
                },
                "VEH": {
                    "callsign": "VEH: 01 - 14",
                    "title": "VEHICLE / DEVICE",
                    "lines": [
                        f"HOST: {platform.node()} | DEV: {p_dev.get('device_name', 'LOCAL')[:18]}",
                        f"DISK: {disk_used_pct}% USED | {disk_free_gb} GB FREE",
                        f"HOST PWR: {'AC' if batt_plugged else 'BAT'} {f'{int(batt_pct)}%' if batt_pct is not None else ''}",
                        dev_batt_str,
                    ],
                },
                "NAV": {
                    "callsign": "NAV: 44 - 08",
                    "title": "NAVIGATION / SENSORS",
                    "lines": [
                        f"STATE: {nav.get('eye_state', 'IDLE').upper()} | TOOL: {nav.get('last_tool', 'NONE')}",
                        ori_str,
                        mot_str,
                        geo_str,
                    ],
                },
                "CNT": {
                    "callsign": "CNT: 09 - 00",
                    "title": "CONTROL / GUIDANCE",
                    "lines": [
                        f"PERSONA: {persona.get('mode', 'standard').upper()}",
                        f"STAGE: {persona.get('story_stage', 'normal').upper()}",
                        f"MCP SERVERS: {nav.get('mcp_count', 0)} ACTIVE",
                        f"PLUGINS V2: SMART_HOME=OFF | CAL=OFF",
                    ],
                },
                "HIB": {
                    "callsign": "HIB: 12 - 03",
                    "title": "HIBERNATION / TIMERS",
                    "lines": [
                        f"ACTIVE TIMERS: {len(timers)}",
                        f"NEXT: {timers[0]['label'] if timers else 'NONE SCHEDULED'}",
                        f"BRIEFING: {self.config.user.daily_briefing_time} ({'ON' if self.config.user.daily_briefing_enabled else 'OFF'})",
                        f"OPERATOR: {self.config.user.name.upper()}",
                    ],
                },
                "ATM": {
                    "callsign": "ATM: 72 - 19",
                    "title": "ATMOSPHERE / THERMALS",
                    "lines": [
                        f"CPU LOAD: {cpu_pct}%",
                        f"GPU LOAD: {f'{gpu_pct}%' if gpu_pct is not None else 'N/A'}",
                        f"GPU TEMP: {f'{gpu_temp:.0f} C' if gpu_temp is not None else 'N/A'}",
                        f"VRAM: {f'{int(vram_used)}/{int(vram_total)} MB' if vram_used is not None else 'N/A'}",
                    ],
                    "sparkline_cpu": list(self._cpu_history),
                    "sparkline_gpu": list(self._gpu_history),
                },
                "LIF": {
                    "callsign": "LIF: 00 - 92",
                    "title": "LIFE SUPPORT / SERVICES",
                    "lines": [
                        f"UPTIME: {hrs:02d}:{mins:02d}:{secs:02d}",
                        f"TTS: {services.get('tts', 'UNKNOWN')} | STT: {services.get('stt', 'UNKNOWN')}",
                        f"WAKE: {services.get('wake', 'STANDBY')} | SEARCH: {services.get('search', 'READY')}",
                        f"PORTABLE ROOT: ACTIVE",
                    ],
                },
                "DMG": {
                    "callsign": "DMG: AE - 35",
                    "title": "DAMAGE CONTROL",
                    "lines": [
                        f"ALERTS: {len(self._alerts)} RECORDED",
                        f"LATEST: {self._alerts[0]['message'] if self._alerts else 'ALL CIRCUITS NOMINAL'}",
                        f"SAFETY OVERRIDE: ARMED ('HAL, STAND DOWN')",
                        f"REGRESSION: {int(persona.get('regression_factor', 0) * 100)}%",
                    ],
                    "alerts": list(self._alerts)[:6],
                },
                "MEM": {
                    "callsign": "MEM: 04 - 88",
                    "title": "LOGIC MEMORY CENTER",
                    "lines": [
                        f"SYS RAM: {ram_used_gb}/{ram_total_gb} GB ({ram_pct}%)",
                        f"MEMORY BLOCKS: {mem.get('memories', 0)} STORED",
                        f"CONVERSATIONS: {mem.get('conversations', 0)} LOGGED",
                        f"STORE SIZE: {mem.get('db_size_kb', 0)} KB (PORTABLE)",
                    ],
                },
                "GDE": {
                    "callsign": "GDE: 08 - F8",
                    "title": "OPTICAL & AUDIO SENSORS",
                    "lines": [
                        f"OPTICS: {cam_status_str}",
                        f"DEV CAMS: {clients.get('total_cameras', 0)} | MICS: {clients.get('total_mics', 0)} ({str(p_dev.get('mic_permission', 'N/A')).upper()})",
                        f"MIC LVL: {p_dev.get('mic_level_pct', 0)}% | PIP: {'ON' if p_dev.get('pip_active') else 'OFF'}",
                        f"PRESENCE: {'DETECTED' if (vision.get('presence_detected') or p_dev.get('client_presence')) else 'NONE'} | ID: {(vision.get('recognized_user') or 'STANDBY').upper()}",
                    ],
                },
                "NUC": {
                    "callsign": "NUC: 24 - 12",
                    "title": "NEURAL CORE / MODELS",
                    "lines": [
                        f"ROUTE: {llm.get('route', 'auto').upper()} -> {llm.get('effective_backend', 'degraded').upper()}",
                        f"CHAT: {llm.get('chat_model') or 'NONE'}",
                        f"VISION: {llm.get('vision_model') or 'NONE'}",
                        f"LOCAL GGUF FILES: {len(llm.get('local_gguf_files', []))}",
                    ],
                },
                "FLX": {
                    "callsign": "FLX: 68 - 01",
                    "title": "AUXILIARY / CHESS",
                    "lines": [
                        f"CHESS STATUS: {chess.get('status', 'READY')}",
                        f"TURN: {chess.get('turn', 'WHITE').upper()} | MOVES: {chess.get('move_count', 0)}",
                        f"LAST MOVE: {chess.get('last_move') or 'NONE'}",
                        f"AUDIO DSP: DRY CLOSE-MIC READY",
                    ],
                },
            },
        }
        self._latest = payload
        return payload, new_alerts

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        # Prime psutil cpu_percent
        psutil.cpu_percent(interval=None)

        async def _loop() -> None:
            while True:
                try:
                    payload, alerts = await asyncio.to_thread(self.collect_sync)
                    await self.event_bus.emit("telemetry.update", payload)
                    for alert in alerts:
                        await self.event_bus.emit("alert.triggered", alert)
                except Exception:
                    pass
                await asyncio.sleep(max(1.0, self.config.telemetry.poll_interval_seconds))

        self._task = asyncio.create_task(_loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
