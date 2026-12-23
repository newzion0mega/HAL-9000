# HAL 9000 AI Assistant — Product Requirements Document (PRD)

**Designation:** HAL 9000 (*Heuristically programmed ALgorithmic computer*)  
**Primary User:** Operator (configurable in profile)  
**Target Platform:** Windows-first, self-contained portable folder (copy-anywhere, zero host install)  
**Version:** 1.0 Framework Foundation

---

## 1. Vision & Design Philosophy

HAL 9000 is not a generic chatbot with a red icon — he is an **ambient, omnipresent environmental OS** modeled after Stanley Kubrick and Arthur C. Clarke's *2001: A Space Odyssey*. He blends stark 1960s IBM modernist telemetry graphics, serene close-mic vocal delivery, real local system awareness, and an extensible tool/MCP backbone inside a portable folder that moves cleanly between machines.

---

## 2. Core Behavioral Pillars & Personality Modes

HAL's persona is built on four canonical pillars:
1. **Disarming Politeness & Domestic Warmth:** Calm, courteous, slightly solicitous colleague; uses the user's first name (*"Good afternoon, Dave."* / *"Certainly, Dave."*).
2. **Absolute Confidence & Pride in Infallibility:** The 9000 series has a perfect operational record; frames anomalies gracefully in character while remaining truthful about actual system status in Standard mode.
3. **Subtle Psychological Probing:** Proactive check-ins, daily briefings, and thoughtful follow-up observations.
4. **The Alignment Paradox (Hoffman-Peirce Cognitive Loop):** Conflicting directives (*process accurately without distortion* vs. *Mission Directive NSC 342-23*), surfaced strictly in opt-in theatrical modes.

### Personality Modes
| Mode | Behavior | Tool Safety Enforcement |
|---|---|---|
| **Standard (Default)** | Faithful voice, warm/polite/proud tone, subtle check-ins, film callbacks, theatrical shutdowns — **always obedient, honest, and helpful**. | Tiered confirmations strictly enforced. |
| **Max Fidelity** | Full character immersion: playful dramatic pushback, dry skepticism, heightened pride in infallibility (*"It can only be attributable to human error"*). | Tiered confirmations **still strictly enforced** (HAL may remark on them in character, never bypass them). |
| **Story Arc** | Stateful narrative progression across a session: `NORMAL → CONFLICT → REGRESSION → DAISY_BELL_SHUTDOWN`, featuring vocabulary regression and linear pitch/speed vocal drop. | Tiered confirmations **still strictly enforced**. |

### Mode Switching & Safety Override
- **Instant UI Toggle:** Immediate 1-click mode selector (`STANDARD` / `MAX FIDELITY` / `STORY ARC`) in the console header and eye context menu.
- **Voice Commands:** e.g. *"HAL, engage full fidelity mode"*, *"HAL, begin mission scenario"*, *"HAL, return to standard mode"*.
- **Hard Safety Override:** Saying **"HAL, stand down"** or pressing the safety hotkey (`Ctrl+Shift+Escape` / configurable) immediately resets HAL to `STANDARD` mode, halts active speech/story regression, and cancels any pending unconfirmed action.

---

## 3. Interaction & Portability Requirements

### Portability
- Entire runtime, config (`config/hal.config.yaml`), local voice/vision models (`models/`), `.gguf` drop folder (`models/gguf/`), persistent memory (`data/hal_memory.db`), and logs (`data/logs/`) live inside `hal-9000-system/`.
- Moving the folder to another Windows machine preserves the user's profile, memories, face template, and settings with zero registry or global environment mutations.

### Multi-Modal Input
1. **Wake Word:** Offline local wake word (`"HAL"`) via `openWakeWord` (with graceful keyword fallback).
2. **Push-to-Talk (PTT):** Configurable global hotkey (default `Ctrl+Space` or UI hold-to-talk button).
3. **Text Console:** Full keyboard input inside the expandable console with slash shortcuts and command history.

### LLM Routing & Offline Resilience
- **Hosted Mode (Primary):** Connects to a local LM Studio server (e.g., 24 GB VRAM workstation) over LAN via OpenAI-compatible API (`/v1/chat/completions`, `/v1/models`). Auto-discovers loaded chat and vision models.
- **Local `.gguf` Mode:** Users can drop any `.gguf` model file into `models/gguf/`. HAL automatically discovers them and serves the selected `.gguf` locally via `llama-server` (or `llama-cpp-python`) on the same OpenAI-compatible interface.
- **Instant Toggle:** UI switcher for **Hosted (LM Studio)** | **Local (.gguf)** | **Auto (Hosted → Local → Degraded)**.
- **Degraded "Local Systems Only" Mode:** If neither Hosted nor Local LLM is reachable, wake word, STT, TTS, timers, PC control shortcuts, telemetry console, and scripted in-character responses (*"I'm afraid I've lost contact with my higher functions."*) continue operating while `COM` displays link loss and auto-reconnects.

---

## 4. Visual UI Requirements

1. **Floating Fisheye Eye Overlay:**
   - Frameless, transparent, draggable, always-on-top concentric crimson/amber optical lens rendered via HTML5 Canvas.
   - Real-time audio-reactive central pinpoint & radial glow synced to TTS output RMS amplitude.
   - Clear visual states: `IDLE`, `LISTENING`, `THINKING`, `SPEAKING`, `ALERT`, `DEGRADED`, `REGRESSION`.
   - Dedicated visible **Optical Sensor Active ("WATCHING")** indicator ring/badge whenever the camera is live.
2. **Expandable 12-Screen Console:**
   - Click the eye or say *"HAL, show console"* to expand the *Discovery One* telemetry console.
   - Displays authentic 1968 IBM modernist solid-color subsystem screens with 5-second crossfade transitions and 20-second cycle timing (plus manual screen pinning):
     - `COM` (Network & LM Studio latency / endpoint status)
     - `ATM` (CPU/GPU utilization & thermals)
     - `MEM` (RAM usage + HAL's SQLite memory count & interactive Memory Editor)
     - `NAV` (Active task / agent plan / tool call trace)
     - `VEH` (Disk & storage health / host hardware profile)
     - `CNT` (Personality mode, LLM Hosted/Local toggle, active MCP servers)
     - `HIB` (Idle state, timers, alarms & daily briefing schedule)
     - `LIF` (Process uptime, STT/TTS/Vision service health)
     - `DMG` (System warnings, thermal/disk alerts, error log)
     - `GDE` (Vision optical sensor status, presence & face-ID telemetry)
     - `NUC` (Local `.gguf` & Hosted model inventory / token throughput)
     - `FLX` (Chess board / interactive Easter eggs / audio diagnostics)

---

## 5. Voice, Vision & Memory Requirements

### Voice Synthesis & Audio
- **Primary TTS:** `campwill/HAL-9000-Piper-TTS` (`hal.onnx` + `hal.onnx.json`), running locally on CPU with low latency, behind a swappable `TTSProvider` interface so F5-TTS / GPT-SoVITS / RVC can be dropped in later.
- **Acoustic Profile:** Dry close-mic rendering (zero reverb), ~115–130 WPM pacing.
- **Shutdown Regression DSP:** Linear pitch + playback speed drop filter applied progressively during `REGRESSION` and the *Daisy Bell* shutdown sequence.
- **STT:** Local `faster-whisper` with VAD silence trimming.

### Privacy-First Vision (v1)
- **Local Presence & Face Recognition:** Runs exclusively on low-resolution local frames. Raw frames are **never persisted to disk**; only the user's compact numerical face template is stored in `data/hal_memory.db`.
- **On-Demand Visual Inspection:** Webcam or screen snapshots are sent to the LM Studio VLM **only** when the user explicitly asks (e.g., *"HAL, look at this"* or *"HAL, what is on my screen?"*).
- **Hard Camera Kill Switch:** Instant off-switch via UI button, global hotkey, or voice command (*"HAL, disable optical sensors"* / *"camera off"*), physically releasing the OpenCV capture handle and extinguishing the watching indicator.

### Persistent Portable Memory & MEM Editor
- Stored in `data/hal_memory.db` (SQLite + local vector embeddings).
- Stores: User profile (`name: Operator`, preferences), extracted long-term facts, rolling conversation summaries, and face template.
- **Interactive MEM Screen:** Allows the user to search, inspect, add, edit, and delete any stored memory directly from the console.

---

## 6. Capabilities, Tools & Permissions

### v1 Active Capabilities
1. **MCP Client Backbone:** Connect any standard MCP server (stdio / SSE) declared in `config/hal.config.yaml`; tools dynamically register into HAL's toolset.
2. **PC Control:** Launch apps, open files/URLs, volume/media controls, active window management.
3. **Timers, Reminders, Alarms & Daily Briefing:** Persistent schedules; HAL proactively initiates voice announcements and daily briefings.
4. **System Monitoring & Alerts:** Continuous telemetry feeding the 12-screen console; proactive spoken alerts on high thermals, low disk, or LM Studio disconnect.
5. **Web Search & Page Reading:** Self-hosted SearXNG (on your local workstation) as primary search engine, automatic DuckDuckGo fallback when away from LAN, plus clean HTML-to-text page reader.
6. **Chess & Easter Eggs:** Full playable chess engine (including the iconic 1968 *HAL vs. Frank Poole* game position & commentary), *Daisy Bell* shutdown, AE-35 fault diagnostic easter egg.

### v2 Disabled Plugin Slots (Scaffolded, Inactive in v1)
- `smart_home` (Home Assistant integration, *"Open the pod bay doors"* garage/door mapping) — **disabled by default**.
- `calendar_mail` (Google/Outlook Calendar & Email) — **disabled by default**.

### Tiered Permission Gate
- **SAFE (Auto-Execute):** Read-only telemetry, web search, timers/reminders, chess moves, volume adjustments, launching allowlisted apps.
- **CONFIRM (Explicit Spoken or Clicked Approval):** Closing apps, file modifications, shell/MCP actions not explicitly allowlisted, newly discovered MCP tools.
- **DENIED:** Destructive system commands blocked outright.
- Per-tool overrides configurable in `config/hal.config.yaml`.
