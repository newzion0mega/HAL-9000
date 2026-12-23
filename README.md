# HAL 9000 Assistant Framework

A standalone, portable, local-first AI assistant inspired by the **HAL 9000** computer from *2001: A Space Odyssey*, paired with an optional Android companion app.

## Repository Layout

- **[`hal-9000-system/`](hal-9000-system/)** — Portable Python/FastAPI core, Piper TTS + `faster-whisper` STT, SQLite semantic memory, LM Studio / local `.gguf` LLM routing, 12-screen telemetry console UI (TypeScript + Vite, optional Tauri wrapper), and specifications.
- **[`hal-9000-android/`](hal-9000-android/)** — Native Kotlin Android companion app with floating overlay, voice recorder, capture bridge, and console viewer.

## Quick Start (`hal-9000-system`)

1. **Copy the example config** (or let `HAL.bat` generate defaults automatically on first run):
   ```powershell
   Copy-Item hal-9000-system\config\hal.config.example.yaml hal-9000-system\config\hal.config.yaml
   ```
   Edit `config/hal.config.yaml` with your operator name, LM Studio base URL (e.g., `http://192.168.1.50:1234/v1`), and optional SearXNG URL.

2. **Install Python dependencies** (requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/)):
   ```powershell
   cd hal-9000-system
   uv sync
   ```

3. **Fetch voice & offline font assets** (downloads `hal.onnx` + `hal.onnx.json` and UI fonts):
   ```powershell
   uv run python scripts\fetch_assets.py
   ```
   > Optional: drop `.gguf` models into `hal-9000-system/models/gguf/` for offline local inference. `faster-whisper` STT models download automatically into `models/stt/` on first voice run.

4. **Build the web console UI** (requires Node.js 18+):
   ```powershell
   cd src\ui
   npm install
   npm run build
   cd ..\..
   ```

5. **Run HAL 9000:**
   ```powershell
   .\HAL.bat
   ```
   Starts both HTTP (`:9000`) and self-signed HTTPS (`:9443`, auto-generated into `data/certs/` for mobile mic/camera permissions).

## Android Companion (`hal-9000-android`)

1. Open `hal-9000-android/` in Android Studio (or build with `./gradlew assembleDebug`).
2. On first launch, tap the server badge to configure your HAL 9000 HTTPS endpoint (LAN or Tailscale). You can also customize the default placeholders in `app/src/main/kotlin/com/discoveryone/hal9000/HalPrefs.kt`.

## Notes

- Runtime data (`data/`), local configs (`config/hal.config.yaml`), generated TLS certificates/keys, large model weights, virtual environments, and compiled APKs are excluded via `.gitignore`.
- See [hal-9000-system/specs/PRD.md](hal-9000-system/specs/PRD.md), [hal-9000-system/specs/ARCHITECTURE.md](hal-9000-system/specs/ARCHITECTURE.md), and [hal-9000-system/specs/UI_SPEC.md](hal-9000-system/specs/UI_SPEC.md) for architecture and design details.
