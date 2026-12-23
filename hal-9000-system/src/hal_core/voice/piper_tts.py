"""Piper ONNX HAL 9000 TTS provider with dry close-mic conditioning & Daisy Bell regression DSP."""
from __future__ import annotations

import io
import wave
from pathlib import Path
from typing import Any

import numpy as np

from ..config import HALConfig
from .base import AudioClip, TTSProvider


def apply_hal_dsp(
    pcm_int16: np.ndarray,
    sample_rate: int,
    regression_factor: float = 0.0,
) -> tuple[np.ndarray, int]:
    """Dry close-mic conditioning + linear pitch/speed drop during shutdown regression.

    Kubrick's iconic HAL shutdown dropped pitch and playback speed linearly together
    (tape varispeed effect). Resampling PCM length by 1 / speed_factor and keeping
    the playback sample rate constant faithfully reproduces that exact varispeed drop!
    """
    if pcm_int16.size == 0:
        return pcm_int16, sample_rate

    audio = pcm_int16.astype(np.float32) / 32768.0

    # Dry close-mic DC offset removal & gentle normalization (zero reverb)
    audio = audio - float(np.mean(audio))
    peak = float(np.max(np.abs(audio)))
    if peak > 1e-5:
        audio = audio * (0.90 / peak)

    reg = max(0.0, min(0.95, float(regression_factor)))
    if reg > 0.01:
        # Varispeed factor: 1.0 (normal) -> 0.48 (deep, slow Daisy Bell regression)
        speed_factor = 1.0 - 0.52 * reg
        new_len = max(1, int(round(audio.size / speed_factor)))
        x_old = np.linspace(0.0, 1.0, audio.size, dtype=np.float64)
        x_new = np.linspace(0.0, 1.0, new_len, dtype=np.float64)
        audio = np.interp(x_new, x_old, audio).astype(np.float32)
        # Slight amplitude attenuation as logic blocks are removed
        audio *= 1.0 - 0.25 * reg

    clipped = np.clip(audio * 32767.0, -32768.0, 32767.0).astype(np.int16)
    return clipped, sample_rate


def encode_wav(pcm_int16: np.ndarray, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_int16.tobytes())
    return buf.getvalue()


class PiperTTSProvider(TTSProvider):
    name = "piper"

    def __init__(self, model_path: Path, config_path: Path, speaking_rate: float = 0.96) -> None:
        self.model_path = Path(model_path)
        self.config_path = Path(config_path)
        self.speaking_rate = speaking_rate
        self._voice: Any = None
        self._load_error: str | None = None

    def is_available(self) -> bool:
        return self.model_path.exists() and self.config_path.exists()

    @property
    def load_error(self) -> str | None:
        return self._load_error

    def _ensure_loaded(self) -> bool:
        if self._voice is not None:
            return True
        if not self.is_available():
            self._load_error = f"Missing Piper model at {self.model_path}"
            return False
        try:
            from piper.voice import PiperVoice

            self._voice = PiperVoice.load(str(self.model_path), config_path=str(self.config_path))
            self._load_error = None
            return True
        except Exception as exc:
            self._load_error = str(exc)
            return False

    def synthesize(self, text: str, regression_factor: float = 0.0) -> AudioClip | None:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return None
        if not self._ensure_loaded():
            return None

        length_scale = 1.0 / max(0.5, min(1.5, self.speaking_rate))
        pcm_chunks: list[np.ndarray] = []
        sample_rate = 22050

        try:
            # piper-tts >= 1.3 returns AudioChunk objects via voice.synthesize()
            from piper.config import SynthesisConfig

            syn_cfg = SynthesisConfig(length_scale=length_scale)
            for chunk in self._voice.synthesize(cleaned, syn_config=syn_cfg):
                sample_rate = int(chunk.sample_rate)
                pcm_chunks.append(np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16))
        except Exception:
            # piper-tts 1.2 fallback via synthesize_raw / synthesize(wav_file)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                self._voice.synthesize(cleaned, wf, length_scale=length_scale)
            buf.seek(0)
            with wave.open(buf, "rb") as rf:
                sample_rate = rf.getframerate()
                pcm_chunks.append(np.frombuffer(rf.readframes(rf.getnframes()), dtype=np.int16))

        if not pcm_chunks:
            return None

        pcm = np.concatenate(pcm_chunks)
        processed, out_sr = apply_hal_dsp(pcm, sample_rate, regression_factor=regression_factor)
        wav_bytes = encode_wav(processed, out_sr)
        duration = round(processed.size / float(out_sr), 3)
        return AudioClip(
            wav_bytes=wav_bytes,
            sample_rate=out_sr,
            duration_seconds=duration,
            provider=self.name,
        )


class SilentTTSProvider(TTSProvider):
    name = "silent"

    def is_available(self) -> bool:
        return True

    def synthesize(self, text: str, regression_factor: float = 0.0) -> AudioClip | None:
        return None


def create_tts_provider(config: HALConfig) -> TTSProvider:
    kind = config.voice.tts_provider.lower()
    if kind == "piper":
        return PiperTTSProvider(
            model_path=config.resolve_path(config.voice.piper_model_path),
            config_path=config.resolve_path(config.voice.piper_config_path),
            speaking_rate=config.voice.speaking_rate,
        )
    if kind == "silent":
        return SilentTTSProvider()
    # Future providers (f5_tts, gpt_sovits) fall back gracefully to Piper until configured
    return PiperTTSProvider(
        model_path=config.resolve_path(config.voice.piper_model_path),
        config_path=config.resolve_path(config.voice.piper_config_path),
        speaking_rate=config.voice.speaking_rate,
    )
