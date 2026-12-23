# HAL 9000 Local Models Directory

Everything in this folder stays portable with `hal-9000-system/`.

## Subfolders

- **`gguf/`** — **Drop any `.gguf` LLM model files here!**
  HAL automatically detects `.gguf` files in `models/gguf/` and lists them in the `NUC` console screen. Use the **HOSTED / LOCAL .GGUF / AUTO** toggle in the console to switch immediately between your LM Studio workstation and any local `.gguf` model in this folder.
- **`tts/`** — `hal.onnx` and `hal.onnx.json` from `campwill/HAL-9000-Piper-TTS`.
- **`stt/`** — Local `faster-whisper` cache (populated automatically when voice STT runs).
- **`wakeword/`** — Local `openWakeWord` models.
- **`vision/`** — Lightweight local face detection / recognition models.
