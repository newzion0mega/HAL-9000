"""Local faster-whisper Speech-to-Text wrapper for HAL 9000."""
from __future__ import annotations

import asyncio
import io
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

from ..config import HALConfig


def _decode_to_16k_float32(path: Path) -> np.ndarray:
    """Decode any audio container (.webm, .mp4, .ogg, .wav) to 16 kHz mono float32 for faster-whisper."""
    # Fast path for standard uncompressed PCM WAV
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                sr = wf.getframerate()
                ch = wf.getnchannels()
                raw = wf.readframes(wf.getnframes())
            pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if ch > 1:
                pcm = pcm.reshape(-1, ch).mean(axis=1)
            if sr != 16000 and pcm.size > 0:
                new_len = int(round(pcm.size * (16000.0 / sr)))
                x_old = np.linspace(0.0, 1.0, pcm.size)
                x_new = np.linspace(0.0, 1.0, max(1, new_len))
                pcm = np.interp(x_new, x_old, pcm).astype(np.float32)
            return pcm
        except Exception:
            pass

    # Primary decoder for browser MediaRecorder WebM/Opus/MP4 via PyAV (compatible with av>=16)
    try:
        import av

        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        chunks: list[np.ndarray] = []
        with av.open(str(path), mode="r") as container:
            for frame in container.decode(audio=0):
                for rf in resampler.resample(frame):
                    chunks.append(rf.to_ndarray().flatten().astype(np.float32) / 32768.0)
        if chunks:
            return np.concatenate(chunks)
    except Exception:
        pass

    # Fallback decoder via ffmpeg CLI if present
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        out = subprocess.check_output(
            [ffmpeg, "-v", "error", "-i", str(path), "-ar", "16000", "-ac", "1", "-f", "f32le", "pipe:1"],
            stderr=subprocess.DEVNULL,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return np.frombuffer(out, dtype=np.float32)

    return np.zeros(0, dtype=np.float32)


HALLUCINATION_STRINGS = {
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "you",
    "you.",
    "bye",
    "bye.",
    "mbc",
    "subtitles by",
    "[blank_audio]",
}


class WhisperSTT:
    def __init__(self, config: HALConfig) -> None:
        self.config = config
        self._model: Any = None
        self._available: bool | None = None
        self._error: str | None = None

    def is_available(self) -> bool:
        if self._available is None:
            try:
                import faster_whisper  # noqa: F401
                self._available = True
            except Exception as exc:
                self._available = False
                self._error = f"faster-whisper not installed ({exc})"
        return self._available

    @property
    def status(self) -> dict[str, Any]:
        return {
            "available": self.is_available(),
            "loaded": self._model is not None,
            "model": self.config.voice.stt_model,
            "error": self._error,
        }

    def _ensure_loaded(self) -> bool:
        if self._model is not None:
            return True
        if not self.is_available():
            return False
        try:
            from faster_whisper import WhisperModel

            cache_dir = self.config.resolve_path("models/stt")
            cache_dir.mkdir(parents=True, exist_ok=True)
            device = self.config.voice.stt_device
            compute = "int8" if device in ("cpu", "auto") else "float16"
            self._model = WhisperModel(
                self.config.voice.stt_model,
                device="cpu" if device == "auto" else device,
                compute_type=compute,
                download_root=str(cache_dir),
            )
            self._error = None
            return True
        except Exception as exc:
            self._error = str(exc)
            return False

    async def transcribe_audio_bytes(self, audio_bytes: bytes, suffix: str = ".wav") -> str:
        """Transcribe WAV/WebM audio bytes offline using faster-whisper."""
        if not audio_bytes:
            return ""

        def _run() -> str:
            if not self._ensure_loaded():
                return ""
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
                tf.write(audio_bytes)
                tmp_path = Path(tf.name)
            try:
                audio_f32 = _decode_to_16k_float32(tmp_path)
                if audio_f32.size < 1600:  # < 100ms
                    return ""
                segments, _ = self._model.transcribe(
                    audio_f32,
                    vad_filter=True,
                    vad_parameters={"min_silence_duration_ms": 400},
                    language="en",
                    initial_prompt="HAL 9000, Discovery One, Daisy Bell, AE-35, open console, close console, look at the camera, stand down.",
                    no_speech_threshold=0.65,
                    condition_on_previous_text=False,
                )
                text = " ".join(seg.text.strip() for seg in segments).strip()
                if text.lower().strip(" .,!?") in HALLUCINATION_STRINGS or len(text) < 2:
                    return ""
                return text
            finally:
                try:
                    tmp_path.unlink(missing_ok=True)
                except Exception:
                    pass

        return await asyncio.to_thread(_run)
