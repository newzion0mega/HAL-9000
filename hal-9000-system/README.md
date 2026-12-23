# HAL 9000 AI Assistant Framework

A standalone, self-contained, portable AI assistant inspired by the **HAL 9000** computer from *2001: A Space Odyssey*.

## Highlights

- **Portable Single Folder:** Copy `hal-9000-system/` to any Windows machine and run `HAL.bat`. Config, SQLite memory, face template, and models move with it.
- **Flexible Local LLM Routing:**
  - **Hosted (LM Studio):** Connects over LAN to your LM Studio server with auto-discovery of chat + vision models.
  - **Local (`.gguf` Drop Folder):** Drop `.gguf` files into `models/gguf/` and toggle **LOCAL .GGUF** anytime.
  - **Degraded Local Systems Only:** When unreachable, timers, PC control, telemetry, and in-character HAL lines stay operational.
- **Floating Fisheye Eye + Expandable 12-Screen Console:**
  - Audio-reactive crimson/amber Canvas optical lens with a live **OPTICAL** watching indicator.
  - 12 authentic 1968 IBM modernist telemetry screens (`COM`, `VEH`, `NAV`, `CNT`, `HIB`, `ATM`, `LIF`, `DMG`, `MEM`, `GDE`, `NUC`, `FLX`) driven by real system and HAL telemetry, with 5s crossfade / 20s cycle timing.
- **Personality Modes & Safety Override:**
  - Instant UI toggle + voice switching between **Standard**, **Max Fidelity**, and **Story Arc** (`Normal → Conflict → Regression → Daisy Bell`).
  - Say **"HAL, stand down"** or click **STAND DOWN** to immediately reset to Standard mode.
- **Privacy-First Vision, Piper HAL Voice, Persistent Memory (`MEM`), MCP Client & Tiered Permissions.**

## Quick Start

1. Run `HAL.bat` (or `uv run hal-core`).
2. Update `config/hal.config.yaml` with your LM Studio workstation URL (e.g., `http://192.168.1.50:1234/v1`) and SearXNG URL.
3. Optional: Drop `.gguf` files into `models/gguf/` for offline local inference.

See [specs/PRD.md](specs/PRD.md), [specs/ARCHITECTURE.md](specs/ARCHITECTURE.md), and [specs/UI_SPEC.md](specs/UI_SPEC.md) for full specifications.
