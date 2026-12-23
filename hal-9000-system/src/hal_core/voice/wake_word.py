"""Wake word (openWakeWord) + global hotkey controller (Push-to-Talk & Safety Stand Down)."""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from ..config import HALConfig
from ..events import EventBus


class WakeAndHotkeyManager:
    """Manages optional native microphone wake-word detection and Windows global hotkeys.

    Degrades gracefully if optional desktop/audio extras (`openwakeword`, `sounddevice`, `pynput`)
    are not installed — the WebView UI still provides Push-to-Talk, Web Speech wake fallback,
    and keyboard shortcuts.
    """

    def __init__(
        self,
        config: HALConfig,
        event_bus: EventBus,
        on_stand_down: Callable[[], Awaitable[None]],
        on_camera_toggle: Callable[[], Awaitable[None]],
    ) -> None:
        self.config = config
        self.event_bus = event_bus
        self._on_stand_down = on_stand_down
        self._on_camera_toggle = on_camera_toggle
        self._hotkey_listener: Any = None
        self._wake_available = self._check_module("openwakeword")
        self._audio_available = self._check_module("sounddevice")
        self._hotkeys_available = self._check_module("pynput")
        self._loop: asyncio.AbstractEventLoop | None = None

    @staticmethod
    def _check_module(name: str) -> bool:
        try:
            __import__(name)
            return True
        except Exception:
            return False

    def status(self) -> dict[str, Any]:
        return {
            "wake_word_enabled": self.config.voice.wake_word_enabled,
            "wake_word_phrase": self.config.voice.wake_word_phrase,
            "openwakeword_installed": self._wake_available,
            "sounddevice_installed": self._audio_available,
            "global_hotkeys_active": self._hotkey_listener is not None,
            "push_to_talk_hotkey": self.config.voice.push_to_talk_hotkey,
            "safety_hotkey": self.config.voice.safety_hotkey,
        }

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        if not self._hotkeys_available:
            return
        try:
            from pynput import keyboard

            def _trigger_stand_down() -> None:
                if self._loop:
                    asyncio.run_coroutine_threadsafe(self._on_stand_down(), self._loop)

            def _trigger_camera() -> None:
                if self._loop:
                    asyncio.run_coroutine_threadsafe(self._on_camera_toggle(), self._loop)

            def _trigger_ptt() -> None:
                if self._loop:
                    asyncio.run_coroutine_threadsafe(
                        self.event_bus.emit("voice.ptt_hotkey", {"pressed": True}),
                        self._loop,
                    )

            hotkeys = {
                "<ctrl>+<shift>+<esc>": _trigger_stand_down,
                "<ctrl>+<shift>+v": _trigger_camera,
                "<ctrl>+<space>": _trigger_ptt,
            }
            self._hotkey_listener = keyboard.GlobalHotKeys(hotkeys)
            self._hotkey_listener.daemon = True
            self._hotkey_listener.start()
        except Exception:
            self._hotkey_listener = None

    def stop(self) -> None:
        if self._hotkey_listener is not None:
            try:
                self._hotkey_listener.stop()
            except Exception:
                pass
            self._hotkey_listener = None
