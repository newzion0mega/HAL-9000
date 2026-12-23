"""HAL 9000 Central Agent Orchestrator.

Coordinates:
- Safety overrides ("HAL, stand down") & instant mode switches
- Privacy-first Vision on-demand VLM capture & camera kill switch
- LLM Router (Hosted LM Studio | Local .gguf | Auto | Degraded Local Systems Only)
- Semantic Memory recall & persistence
- Tiered Tool Execution (Built-in + MCP)
- Piper HAL Voice synthesis + Daisy Bell regression sequence
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import HALConfig, save_config
from .events import EventBus
from .llm.router import LLMRouter
from .memory.store import MemoryStore
from .persona.engine import PersonaEngine
from .persona.scripted_lines import (
    AE35_EASTER_EGG,
    BOOT_GREETING,
    CAMERA_ENABLED_LINE,
    CAMERA_KILLED_LINE,
    DAISY_BELL_SEQUENCE,
    LINK_LOST_LINE,
    LINK_RESTORED_LINE,
    MODE_CHANGE_LINES,
    POD_BAY_EASTER_EGG,
    STAND_DOWN_LINE,
    pick_degraded_line,
)
from .persona.state_machine import PersonalityMode, PersonaStateMachine, StoryStage
from .tools.chess_engine import HALChessEngine
from .tools.client_devices import ClientDeviceRegistry
from .tools.mcp_client import MCPClientManager
from .tools.permissions import PermissionGate
from .tools.plugin_slots import CalendarMailPluginSlot, SmartHomePluginSlot
from .tools.registry import ToolRegistry
from .tools.telemetry import TelemetryMonitor
from .tools.timers import TimerManager
from .vision.camera import VisionSystem
from .voice.piper_tts import create_tts_provider
from .voice.wake_word import WakeAndHotkeyManager
from .voice.whisper_stt import WhisperSTT


class HALAgent:
    def __init__(self, config: HALConfig, config_path: Path | None = None) -> None:
        self.config = config
        self.config_path = config_path
        self.event_bus = EventBus()
        self.memory = MemoryStore(
            db_path=config.resolve_path(config.memory.db_path),
            embedding_dim=config.memory.embedding_dim,
            default_user_name=config.user.name,
        )
        self.state_machine = PersonaStateMachine(config.persona)
        self.persona = PersonaEngine(self.state_machine)
        self.llm = LLMRouter(config, self.event_bus)
        self.tts = create_tts_provider(config)
        self.stt = WhisperSTT(config)
        self.vision = VisionSystem(config, self.memory, self.event_bus)
        self.permissions = PermissionGate(config.permissions, self.event_bus)
        self.chess = HALChessEngine()
        self.clients = ClientDeviceRegistry()
        self.mcp = MCPClientManager(config.mcp_servers)
        self.timers = TimerManager(config, self.memory, self.event_bus, self._proactive_speak)

        # Disabled v2 plugin slots (inactive in v1)
        self.plugin_slots = [
            SmartHomePluginSlot(config.plugins.smart_home),
            CalendarMailPluginSlot(config.plugins.calendar_mail),
        ]

        self.eye_state: str = "idle"
        self.turn_count: int = 0
        self.active_session_id: str = self.memory.get_or_init_active_session_id()
        self._daisy_task: asyncio.Task[None] | None = None

        self.telemetry = TelemetryMonitor(config, self.event_bus, self._telemetry_extra)
        self.tools = ToolRegistry(
            config=config,
            permissions=self.permissions,
            memory=self.memory,
            timers=self.timers,
            telemetry=self.telemetry,
            chess_engine=self.chess,
            vision=self.vision,
            mcp_manager=self.mcp,
        )
        self.hotkeys = WakeAndHotkeyManager(
            config=config,
            event_bus=self.event_bus,
            on_stand_down=self.trigger_stand_down,
            on_camera_toggle=self.toggle_camera,
        )

        # Announce LM Studio link changes in character
        self.event_bus.on("llm.link_changed", self._on_link_changed)

    def persist_config(self) -> Path:
        return save_config(self.config, path=self.config_path)

    @property
    def user_name(self) -> str:
        prof = self.memory.get_profile()
        return prof.get("user_name") or self.config.user.name or "Operator"

    def _telemetry_extra(self) -> dict[str, Any]:
        return {
            "llm": self.llm.status_snapshot(),
            "persona": self.state_machine.snapshot(),
            "memory": self.memory.stats(),
            "vision": self.vision.status(),
            "timers": self.timers.list_active(),
            "chess": self.chess.state(),
            "clients": self.clients.summary(),
            "nav": {
                "eye_state": self.eye_state,
                "last_tool": self.tools.last_tool_used,
                "pending_confirmations": len(self.permissions.pending_list()),
                "mcp_count": len(self.mcp.status()["connected_servers"]),
                "turns": self.turn_count,
            },
            "services": {
                "tts": f"PIPER ({'READY' if self.tts.is_available() else 'MISSING'})",
                "stt": "READY" if self.stt.is_available() else "OPTIONAL",
                "wake": "ACTIVE" if self.config.voice.wake_word_enabled else "PAUSED",
                "search": "SEARXNG+DDG",
            },
        }

    async def start(self) -> None:
        await self.mcp.start()
        await self.llm.refresh_status(emit=True)
        await self.llm.start_background_probe()
        await self.telemetry.start()
        await self.timers.start()
        await self.vision.start_background_poll()
        self.hotkeys.start(asyncio.get_running_loop())

        # Prime initial telemetry synchronously
        await asyncio.to_thread(self.telemetry.collect_sync)

    async def stop(self) -> None:
        if self._daisy_task and not self._daisy_task.done():
            self._daisy_task.cancel()
        self.hotkeys.stop()
        await self.vision.stop()
        await self.timers.stop()
        await self.telemetry.stop()
        await self.llm.stop()
        await self.mcp.stop()

    async def _set_eye_state(self, state: str) -> None:
        self.eye_state = state
        await self.event_bus.emit(
            "eye.state",
            {
                "state": state,
                "watching": self.vision.status()["watching"],
                "regression_factor": self.state_machine.regression_factor,
            },
        )

    async def _on_link_changed(self, event: Any) -> None:
        hosted_online = bool(event.payload.get("hosted_online"))
        if hosted_online:
            line = LINK_RESTORED_LINE.format(name=self.user_name)
        else:
            line = LINK_LOST_LINE.format(name=self.user_name)
        await self._emit_hal_reply(line, degraded=not hosted_online, speak=True)

    async def _proactive_speak(self, message: str) -> None:
        await self._emit_hal_reply(message, degraded=self.llm.effective_backend == "degraded", speak=True)

    async def speak_text(self, text: str, regression_factor: float | None = None) -> dict[str, Any] | None:
        reg = self.state_machine.regression_factor if regression_factor is None else regression_factor
        clip = await asyncio.to_thread(self.tts.synthesize, text, reg)
        if clip is None:
            return None
        payload = {
            "audio_b64": clip.to_base64(),
            "sample_rate": clip.sample_rate,
            "duration_seconds": clip.duration_seconds,
            "provider": clip.provider,
            "regression_factor": reg,
            "text": text,
        }
        await self.event_bus.emit("audio.speak", payload)
        return payload

    async def _emit_hal_reply(self, text: str, degraded: bool = False, speak: bool = True) -> dict[str, Any]:
        msg_id = self.memory.log_message(
            "hal",
            text,
            mode=self.state_machine.mode,
            degraded=degraded,
            session_id=self.active_session_id,
        )
        msg = {
            "id": msg_id,
            "session_id": self.active_session_id,
            "role": "hal",
            "text": text,
            "mode": self.state_machine.mode,
            "story_stage": self.state_machine.story_stage,
            "degraded": degraded,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        await self.event_bus.emit("chat.message", msg)
        await self.event_bus.emit(
            "sessions.updated",
            {"active_session_id": self.active_session_id, "sessions": self.memory.list_sessions()},
        )
        audio = None
        if speak:
            await self._set_eye_state("regression" if self.state_machine.story_stage == "regression" else "speaking")
            audio = await self.speak_text(text)
        await self._set_eye_state("degraded" if degraded else "idle")
        return {"message": msg, "audio": audio}

    async def create_new_chat(self, title: str = "New Chat") -> dict[str, Any]:
        """Start a fresh chat session while keeping the previous chat saved in SQLite."""
        sess = self.memory.create_session(title=title)
        self.active_session_id = sess["id"]
        self.memory.set_profile_value("active_session_id", self.active_session_id)
        payload = {
            "active_session_id": self.active_session_id,
            "session": sess,
            "sessions": self.memory.list_sessions(),
            "messages": [],
        }
        await self.event_bus.emit("session.switched", payload)
        return payload

    async def switch_chat(self, session_id: str) -> dict[str, Any] | None:
        sess = self.memory.get_session(session_id)
        if not sess:
            return None
        self.active_session_id = session_id
        self.memory.set_profile_value("active_session_id", session_id)
        messages = self.memory.recent_messages(limit=80, session_id=session_id)
        payload = {
            "active_session_id": self.active_session_id,
            "session": sess,
            "sessions": self.memory.list_sessions(),
            "messages": messages,
        }
        await self.event_bus.emit("session.switched", payload)
        return payload

    async def rename_chat(self, session_id: str, title: str) -> dict[str, Any] | None:
        updated = self.memory.rename_session(session_id, title)
        if not updated:
            return None
        payload = {"active_session_id": self.active_session_id, "sessions": self.memory.list_sessions()}
        await self.event_bus.emit("sessions.updated", payload)
        return {"ok": True, "session": updated, **payload}

    async def delete_chat(self, session_id: str) -> dict[str, Any]:
        deleted = self.memory.delete_session(session_id)
        if session_id == self.active_session_id or not self.memory.get_session(self.active_session_id):
            self.active_session_id = self.memory.get_or_init_active_session_id()
            self.memory.set_profile_value("active_session_id", self.active_session_id)
        messages = self.memory.recent_messages(limit=80, session_id=self.active_session_id)
        payload = {
            "ok": deleted,
            "active_session_id": self.active_session_id,
            "sessions": self.memory.list_sessions(),
            "messages": messages,
        }
        await self.event_bus.emit("session.switched", payload)
        return payload

    async def boot_greeting(self) -> dict[str, Any]:
        hour = datetime.now().hour
        part = "morning" if hour < 12 else ("afternoon" if hour < 18 else "evening")
        line = BOOT_GREETING.format(part_of_day=part, name=self.user_name)
        return await self._emit_hal_reply(line, degraded=self.llm.effective_backend == "degraded", speak=True)

    async def trigger_stand_down(self) -> dict[str, Any]:
        if self._daisy_task and not self._daisy_task.done():
            self._daisy_task.cancel()
        await self.permissions.cancel_all()
        tr = self.state_machine.stand_down("safety_override")
        self.config.persona.mode = tr.mode
        self.config.persona.story_stage = tr.story_stage
        self.persist_config()
        await self.event_bus.emit("mode.changed", self.state_machine.snapshot())
        await self.event_bus.emit("safety.stand_down", {"active": True})
        line = STAND_DOWN_LINE.format(name=self.user_name)
        return await self._emit_hal_reply(line, degraded=self.llm.effective_backend == "degraded", speak=True)

    async def set_mode(
        self,
        mode: PersonalityMode,
        story_stage: StoryStage | None = None,
        announce: bool = True,
    ) -> dict[str, Any]:
        tr = self.state_machine.set_mode(mode, story_stage=story_stage, reason="instant_toggle")
        self.config.persona.mode = tr.mode
        self.config.persona.story_stage = tr.story_stage
        self.persist_config()
        snap = self.state_machine.snapshot()
        await self.event_bus.emit("mode.changed", snap)
        if announce:
            line = MODE_CHANGE_LINES[mode].format(name=self.user_name)
            await self._emit_hal_reply(line, degraded=self.llm.effective_backend == "degraded", speak=True)
        return snap

    async def toggle_camera(self, enabled: bool | None = None) -> dict[str, Any]:
        target = (not self.vision.status()["enabled"]) if enabled is None else bool(enabled)
        st = await self.vision.set_enabled(target)
        self.persist_config()
        line = (CAMERA_ENABLED_LINE if target else CAMERA_KILLED_LINE).format(name=self.user_name)
        await self._emit_hal_reply(line, degraded=self.llm.effective_backend == "degraded", speak=True)
        return st

    async def play_daisy_bell(self) -> dict[str, Any]:
        """Run the iconic progressive pitch/speed drop Daisy Bell shutdown sequence."""
        if self._daisy_task and not self._daisy_task.done():
            self._daisy_task.cancel()

        async def _sequence() -> None:
            self.state_machine.set_mode("story_arc", story_stage="regression", reason="daisy_bell")
            await self.event_bus.emit("mode.changed", self.state_machine.snapshot())
            for raw_line, factor in DAISY_BELL_SEQUENCE:
                self.state_machine.regression_factor = factor
                await self._set_eye_state("regression")
                line = raw_line.format(name=self.user_name)
                msg_id = self.memory.log_message("hal", line, mode="story_arc", degraded=False)
                await self.event_bus.emit(
                    "chat.message",
                    {
                        "id": msg_id,
                        "role": "hal",
                        "text": line,
                        "mode": "story_arc",
                        "story_stage": "regression",
                        "degraded": False,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                )
                audio = await self.speak_text(line, regression_factor=factor)
                wait_s = (audio["duration_seconds"] + 0.5) if audio else 2.2
                await asyncio.sleep(wait_s)
            await self._set_eye_state("idle")

        self._daisy_task = asyncio.create_task(_sequence())
        return {"ok": True, "started": True}

    def snapshot(self) -> dict[str, Any]:
        return {
            "user_name": self.user_name,
            "server": {
                "port": self.config.server.port,
                "https_enabled": self.config.server.https_enabled,
                "https_port": self.config.server.https_port,
            },
            "eye_state": self.eye_state,
            "persona": self.state_machine.snapshot(),
            "llm": self.llm.status_snapshot(),
            "vision": self.vision.status(),
            "client_devices": self.clients.summary(),
            "memory": self.memory.stats(),
            "timers": self.timers.list_active(),
            "chess": self.chess.state(),
            "clients": self.clients.summary(),
            "pending_confirmations": self.permissions.pending_list(),
            "mcp": self.mcp.status(),
            "plugins_v2": [p.status() for p in self.plugin_slots],
            "voice": {
                "tts_provider": self.tts.name,
                "tts_available": self.tts.is_available(),
                "stt": self.stt.status,
                "wake": self.hotkeys.status(),
            },
            "telemetry": self.telemetry.latest,
            "active_session_id": self.active_session_id,
            "sessions": self.memory.list_sessions(),
            "recent_messages": self.memory.recent_messages(limit=50, session_id=self.active_session_id),
            "console_timing": {
                "cycle_seconds": self.config.telemetry.console_cycle_seconds,
                "fade_seconds": self.config.telemetry.console_fade_seconds,
            },
        }

    # --- Local Deterministic Intent Router (works even in Degraded Local Systems Only Mode!) ---

    async def _try_local_command(self, text: str) -> str | None:
        low = text.lower().strip()
        name = self.user_name

        # Camera kill switch / enable voice commands
        if any(k in low for k in ("camera off", "disable camera", "disable optical", "kill camera", "stop watching")):
            await self.vision.set_enabled(False)
            self.persist_config()
            return CAMERA_KILLED_LINE.format(name=name)
        if any(k in low for k in ("camera on", "enable camera", "enable optical")):
            await self.vision.set_enabled(True)
            self.persist_config()
            return CAMERA_ENABLED_LINE.format(name=name)

        # Easter eggs
        if "pod bay door" in low:
            return POD_BAY_EASTER_EGG.format(name=name)
        if "ae-35" in low or "ae 35" in low or "ae35" in low:
            return AE35_EASTER_EGG.format(name=name)
        if "sing daisy" in low or "daisy bell" in low:
            await self.play_daisy_bell()
            return None  # Sequence handles its own lines

        # Timers: "set a timer for 5 minutes for tea"
        m = re.search(r"timer\s+(?:for\s+)?(\d+)\s*(second|sec|minute|min|hour|hr)s?(?:\s+(?:for|called|named)\s+(.+))?", low)
        if m:
            qty = int(m.group(1))
            unit = m.group(2)
            mult = 1 if unit.startswith("sec") else (60 if unit.startswith("min") else 3600)
            label = (m.group(3) or f"{qty} {unit} timer").strip().rstrip(".")
            res = await self.tools.execute("timer_set", {"seconds": qty * mult, "label": label})
            if res.get("ok"):
                return f"Certainly, {name}. I have set a timer for {qty} {unit}s labeled '{label}'."

        # Volume / media shortcuts
        if any(k in low for k in ("mute volume", "mute audio")):
            await self.tools.execute("media_volume", {"action": "mute"})
            return f"Audio output muted, {name}."
        if "volume up" in low or "turn up the volume" in low:
            await self.tools.execute("media_volume", {"action": "up", "steps": 4})
            return f"Increasing audio level, {name}."
        if "volume down" in low or "turn down the volume" in low:
            await self.tools.execute("media_volume", {"action": "down", "steps": 4})
            return f"Lowering audio level, {name}."

        # Chess quick commands
        if "play chess" in low or "new chess" in low:
            res = await self.tools.execute("chess_action", {"action": "new"})
            return f"Certainly, {name}. {res.get('commentary', '')}"
        if "1968 chess" in low or "frank poole" in low:
            res = await self.tools.execute("chess_action", {"action": "film_1968"})
            return res.get("commentary", "")
        cm = re.match(r"^(?:chess\s+move|move)\s+([a-zA-Z0-9+#=-]{2,7})$", text.strip(), re.I)
        if cm:
            res = await self.tools.execute("chess_action", {"action": "move", "move": cm.group(1)})
            return res.get("commentary", "")

        # Remember quick fact: "remember that ..."
        rm = re.match(r"^(?:hal,?\s+)?remember\s+(?:that\s+)?(.+)$", text.strip(), re.I)
        if rm:
            fact = rm.group(1).strip()
            await self.tools.execute("memory_save", {"content": fact, "category": "fact"})
            return f"I have committed that to my logic memory center, {name}."

        # Launch app shortcut in degraded mode
        lm = re.match(r"^(?:hal,?\s+)?(?:open|launch)\s+([a-z0-9._-]+)$", low)
        if lm and lm.group(1) in {a.lower() for a in self.config.permissions.safe_apps}:
            app = lm.group(1)
            res = await self.tools.execute("launch_app", {"app": app})
            return f"Opening {app}, {name}." if res.get("ok") else res.get("message", "")

        return None

    async def handle_user_input(
        self,
        text: str,
        include_vision: str | None = None,
        speak: bool = True,
        client_image_b64: str | None = None,
    ) -> dict[str, Any]:
        cleaned = text.strip()
        if not cleaned:
            return {"ok": False, "error": "Empty input"}

        self.turn_count += 1
        user_msg_id = self.memory.log_message(
            "user",
            cleaned,
            mode=self.state_machine.mode,
            session_id=self.active_session_id,
        )
        await self.event_bus.emit(
            "chat.message",
            {
                "id": user_msg_id,
                "session_id": self.active_session_id,
                "role": "user",
                "text": cleaned,
                "mode": self.state_machine.mode,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )
        await self.event_bus.emit(
            "sessions.updated",
            {"active_session_id": self.active_session_id, "sessions": self.memory.list_sessions()},
        )

        # 1. Highest priority: safety phrase or voice mode switch
        transition = self.state_machine.check_voice_triggers(cleaned)
        if transition is not None:
            if transition.safety_override:
                return await self.trigger_stand_down()
            self.config.persona.mode = transition.mode
            self.config.persona.story_stage = transition.story_stage
            self.persist_config()
            await self.event_bus.emit("mode.changed", self.state_machine.snapshot())
            line = MODE_CHANGE_LINES[transition.mode].format(name=self.user_name)
            return await self._emit_hal_reply(line, degraded=self.llm.effective_backend == "degraded", speak=speak)

        # 2. Local fast commands & easter eggs (also work seamlessly in Degraded mode)
        if "sing daisy" in cleaned.lower() or "daisy bell" in cleaned.lower():
            await self.play_daisy_bell()
            return {"ok": True, "daisy_started": True}

        local_reply = await self._try_local_command(cleaned)
        if local_reply is not None:
            return await self._emit_hal_reply(
                local_reply,
                degraded=self.llm.effective_backend == "degraded",
                speak=speak,
            )

        await self._set_eye_state("thinking")

        # 3. Auto-detect on-demand vision requests ("look at the camera" / "what's on my screen")
        low = cleaned.lower()
        vision_source = include_vision
        if vision_source is None:
            if any(
                p in low
                for p in (
                    "on my screen",
                    "on my phone screen",
                    "on my phone",
                    "look at my screen",
                    "see my screen",
                    "read my screen",
                    "what's this error",
                )
            ):
                vision_source = "screen"
            elif any(
                p in low
                for p in (
                    "look at this",
                    "look at me",
                    "look at the camera",
                    "check the camera",
                    "use the camera",
                    "what do you see",
                    "what am i holding",
                    "through the camera",
                )
            ):
                vision_source = "webcam"

        image_b64: str | None = client_image_b64
        if image_b64 is None and vision_source in ("screen", "webcam"):
            image_b64, note = await self.vision.capture_on_demand_b64(vision_source)
            if image_b64 is None:
                return await self._emit_hal_reply(
                    f"I'm afraid I couldn't inspect the {vision_source}, {self.user_name}. {note}",
                    degraded=self.llm.effective_backend == "degraded",
                    speak=speak,
                )

        # 4. Build HAL system prompt + recalled semantic memories + live host & client device telemetry
        recalled = self.memory.search_memories(cleaned, limit=self.config.memory.max_recall_items)
        system_prompt = self.persona.build_system_prompt(
            user_name=self.user_name,
            recalled_memories=recalled,
            telemetry_summary=self.telemetry.latest.get("summary"),
            vision_context=self.vision.status(),
            client_device=self.clients.primary(),
        )

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for prev in self.memory.recent_messages(limit=12, session_id=self.active_session_id)[:-1]:
            role = "assistant" if prev["role"] == "hal" else "user"
            messages.append({"role": role, "content": prev["content"]})

        if image_b64:
            messages.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": cleaned},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                    ],
                }
            )
        else:
            messages.append({"role": "user", "content": cleaned})

        # 5. Tool-calling agent loop (up to 4 tool steps)
        tool_schemas = self.tools.openai_schemas() if not image_b64 else None
        final_text = ""
        degraded = False

        for _ in range(4):
            resp = await self.llm.chat(messages, tools=tool_schemas, use_vision=bool(image_b64))
            if resp.degraded:
                degraded = True
                final_text = pick_degraded_line(self.user_name)
                break

            if resp.tool_calls:
                messages.append(
                    {
                        "role": "assistant",
                        "content": resp.text or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)},
                            }
                            for tc in resp.tool_calls
                        ],
                    }
                )
                for tc in resp.tool_calls:
                    result = await self.tools.execute(tc.name, tc.arguments)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": self.tools.dump_tool_result(result),
                        }
                    )
                continue

            final_text = resp.text or f"I'm listening, {self.user_name}."
            break

        # 6. Progress Story Arc if active
        arc_tr = self.state_machine.advance_story_turn()
        if arc_tr is not None:
            await self.event_bus.emit("mode.changed", self.state_machine.snapshot())

        return await self._emit_hal_reply(final_text, degraded=degraded, speak=speak)
