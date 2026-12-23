# HAL 9000 AI Assistant — System Architecture

## 1. High-Level Layered Design

```mermaid
flowchart TB
    subgraph UI["HAL Shell (Tauri v2 / Vite TypeScript Canvas)"]
        EYE["Floating Fisheye Eye Overlay<br/>Audio-reactive Canvas + Camera Indicator"]
        CONSOLE["Expandable 12-Screen Console<br/>Real Telemetry + MEM Editor + Mode/LLM Toggles + Chat"]
        AUDIO_OUT["Web Audio Player + AnalyserNode RMS"]
    end

    subgraph API["Local Core Hub (FastAPI + WebSocket on 127.0.0.1:9000)"]
        WS["Bidirectional WS Event Stream"]
        REST["REST Endpoints (Config, MEM CRUD, Models, Vision, Confirmations)"]
    end

    subgraph CORE["HAL Python Core (Portable uv venv)"]
        EVENT["Async Event Bus"]
        PERSONA["Persona Engine & State Machine<br/>Standard | Max Fidelity | Story Arc + Safety Override"]
        ROUTER["LLM Router<br/>Hosted (LM Studio) | Local (.gguf) | Auto | Degraded"]
        MEMORY["SQLite + Local Vector Memory Store"]
        VOICE["Voice Pipeline<br/>openWakeWord -> faster-whisper -> Piper TTS + Pitch/Speed DSP"]
        VISION["Privacy-First Vision<br/>Local Presence/Face-ID + On-Demand VLM + Kill Switch"]
        TOOLS["Tiered Permission Gate + Tool Registry"]
    end

    subgraph EXT["External / Local Providers"]
        LMSTUDIO["LM Studio Server (LAN)<br/>24GB VRAM / 128GB DDR5 / i9-14900K<br/>Chat LLM + Vision VLM"]
        LLAMACPP["Bundled Local llama-server<br/>Serves models/gguf/*.gguf"]
        SEARXNG["Self-Hosted SearXNG<br/>(Fallback: DuckDuckGo)"]
        MCP["External MCP Servers (stdio / SSE)"]
    end

    UI <--> WS
    UI <--> REST
    API <--> EVENT
    EVENT <--> PERSONA
    PERSONA <--> ROUTER
    PERSONA <--> MEMORY
    VOICE <--> EVENT
    VISION <--> EVENT
    PERSONA <--> TOOLS
    ROUTER --> LMSTUDIO
    ROUTER --> LLAMACPP
    VISION -.->|On-demand only| LMSTUDIO
    TOOLS --> SEARXNG
    TOOLS --> MCP
```

---

## 2. Portability Architecture

Every path in `hal_core` resolves relative to `HAL_ROOT` (auto-detected as the parent folder of `src/` or overridden by the `HAL_ROOT` env var):
- `HAL_ROOT/config/hal.config.yaml` — all user settings, endpoints, mode defaults, tool permission tiers, MCP server definitions, and plugin slot toggles.
- `HAL_ROOT/data/hal_memory.db` — single portable SQLite database containing profile, memories, embeddings, conversation summaries, timers/reminders, and the user's face template.
- `HAL_ROOT/models/gguf/` — drop-in folder watched by `models_watcher.py` for `.gguf` files.
- `HAL_ROOT/models/tts/` — `hal.onnx` and `hal.onnx.json`.
- `HAL_ROOT/models/stt/`, `models/wakeword/`, `models/vision/` — local ONNX/CTranslate2 models.
- `HAL_ROOT/.venv/` (or embedded Python) — self-contained Python environment via `uv`.

---

## 3. LLM Routing & Failover Flow

1. **Hosted Mode:** Calls `config.llm.hosted.base_url` (LM Studio OpenAI-compatible API, e.g., `http://<server-ip>:1234/v1`). Auto-discovers models via `GET /v1/models` and separates chat vs. vision model assignments.
2. **Local Mode:** Scans `models/gguf/*.gguf`. When a model is selected (or the first available `.gguf` is picked), `LocalGGUFManager` spawns a managed `llama-server` subprocess (or falls back to in-process `llama-cpp-python` if installed) on `127.0.0.1:9001/v1` and routes OpenAI-compatible calls there.
3. **Auto Mode:** Prefers Hosted LM Studio when healthy (checked by background health probe every 15s); automatically falls back to Local `.gguf` if one exists in `models/gguf/`; otherwise transitions cleanly to **Degraded Local Systems Only Mode**.
4. **Degraded Local Systems Only Mode:**
   - Local intent matcher handles essential commands without an LLM: timers/alarms, volume/media, opening apps/URLs, camera kill switch, mode switch / safety stand-down, chess status, and system diagnostics.
   - General conversation returns curated in-character HAL lines (*"I'm afraid I've lost contact with my higher functions, Dave. Local subsystems remain operational."*).
   - `COM` telemetry screen flags `LINK: OFFLINE` and auto-recovers as soon as the server responds.

---

## 4. WebSocket Event Protocol (`ws://127.0.0.1:9000/ws`)

### Server → UI Events
- `state.snapshot` — Full initial state (eye state, mode, story stage, LLM route, camera active, active timers, memories count, telemetry, pending confirmations).
- `eye.state` — `{ state: "idle"|"listening"|"thinking"|"speaking"|"alert"|"degraded"|"regression", rms: 0..1, watching: bool }`.
- `telemetry.update` — Real-time metrics mapped to all 12 HAL subsystem screens.
- `chat.message` — `{ id, role: "user"|"hal"|"system", text, timestamp, mode, degraded }`.
- `chat.token` — Streaming token chunks for real-time console readout.
- `audio.speak` — `{ audio_b64, sample_rate, text, regression_factor }` (played via Web Audio API with real-time RMS driving the fisheye eye).
- `tool.confirm_request` — `{ request_id, tool_name, arguments, risk_reason, tier }`.
- `mode.changed` — `{ mode, story_stage, reason }`.
- `llm.status` — `{ active_route, hosted_online, hosted_models, local_gguf_files, selected_local_gguf }`.
- `vision.status` — `{ enabled, camera_open, presence_detected, recognized_user, watching }`.
- `alert.triggered` — Proactive alert (timer done, thermal warning, briefing).

### UI → Server Commands
- `chat.send` — `{ text, include_vision?: "webcam"|"screen"|null }`
- `voice.ptt_start` / `voice.ptt_stop`
- `mode.set` — `{ mode: "standard"|"max_fidelity"|"story_arc", story_stage?: "normal"|"conflict"|"regression" }`
- `safety.stand_down` — Immediate reset to `standard`, stops speech, cancels pending tools.
- `llm.set_route` — `{ route: "hosted"|"local"|"auto", hosted_model?: string, local_gguf?: string }`
- `vision.set_enabled` — `{ enabled: bool }` (hard camera kill switch)
- `tool.confirm_response` — `{ request_id, approved: bool }`

---

## 5. Voice & Audio Pipeline

```
Microphone ─► openWakeWord ("HAL") / PTT Hotkey ─► VAD Capture ─► faster-whisper STT
                                                                        │
                                                                 Safety Word Check
                                                                 ("HAL, stand down")
                                                                        │
                                                                 Agent / Persona Loop
                                                                        │
Speakers ◄─ Web Audio (RMS -> Fisheye Glow) ◄─ Pitch/Speed Drop DSP ◄─ Piper HAL ONNX
```

- **Swappable TTS Interface (`TTSProvider`):** `PiperTTSProvider` is the v1 default (`models/tts/hal.onnx`). Future providers (`F5TTSProvider`, `GPTSoVITSProvider`, `SystemFallbackTTSProvider`) implement the single `synthesize(text, regression_factor) -> AudioClip` contract.
- **Shutdown Regression DSP:** Linear resampling & pitch shift (`speed = 1.0 - 0.55 * regression_factor`, `pitch_semitones = -7.0 * regression_factor`) implemented in pure NumPy/SciPy (zero external runtime dependency) so *Daisy Bell* and `REGRESSION` dialogue smoothly slow down and deepen in pitch.

---

## 6. Privacy-First Vision Pipeline

1. **Kill Switch Authority:** `CameraManager` holds the single camera lock. Calling `disable()` immediately calls `cap.release()`, stops the polling thread, and broadcasts `vision.status { watching: false }`.
2. **Local Presence & Face ID:** Captures 320×240 grayscale/RGB frames in memory only (~2 FPS when enabled). Uses OpenCV Haar/YuNet face detector + compact local face descriptor compared against the enrolled user template in `hal_memory.db`. Zero raw images are saved.
3. **On-Demand VLM:** Triggered exclusively by user intent (*"look at this"*, *"what's on my screen"*). Captures a single JPEG frame from webcam or `mss` screen capture, base64-encodes it, and sends it to the LM Studio VLM model.

---

## 7. Tiered Permission & Plugin Architecture

- Every built-in tool and dynamically attached MCP tool declares a `ToolTier` (`SAFE`, `CONFIRM`, `DENIED`).
- `PermissionGate` checks `config.permissions.overrides[tool_name]` first, then falls back to the tool's default tier (all newly discovered MCP tools default to `CONFIRM`).
- `PermissionGate` is architecturally decoupled from `PersonaEngine`: even in `MAX_FIDELITY` or `STORY_ARC` mode, `CONFIRM` tools pause execution and emit `tool.confirm_request` until the user clicks Approve or speaks *"Confirm"*.
- **Plugin Slots (`src/hal_core/tools/plugin_slots/`):** `SmartHomePluginSlot` and `CalendarMailPluginSlot` implement the standard `HALPlugin` interface with `enabled: false` in `hal.config.yaml`, ensuring zero background polling, zero auth prompts, and zero port/tool conflicts until explicitly activated in v2.
