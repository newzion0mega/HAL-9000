"""Swappable TTS/STT interfaces for HAL 9000 voice subsystem."""
from __future__ import annotations

import base64
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class AudioClip:
    wav_bytes: bytes
    sample_rate: int
    duration_seconds: float
    provider: str

    def to_base64(self) -> str:
        return base64.b64encode(self.wav_bytes).decode("ascii")


class TTSProvider(ABC):
    """Abstract interface so Piper can be swapped for F5-TTS, GPT-SoVITS, or RVC later."""

    name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        ...

    @abstractmethod
    def synthesize(self, text: str, regression_factor: float = 0.0) -> AudioClip | None:
        ...
