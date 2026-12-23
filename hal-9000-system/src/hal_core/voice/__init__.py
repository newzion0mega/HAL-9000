"""HAL Voice subsystem package."""
from .base import AudioClip, TTSProvider
from .piper_tts import PiperTTSProvider, SilentTTSProvider, apply_hal_dsp, create_tts_provider
from .wake_word import WakeAndHotkeyManager
from .whisper_stt import WhisperSTT

__all__ = [
    "AudioClip",
    "TTSProvider",
    "PiperTTSProvider",
    "SilentTTSProvider",
    "apply_hal_dsp",
    "create_tts_provider",
    "WhisperSTT",
    "WakeAndHotkeyManager",
]
