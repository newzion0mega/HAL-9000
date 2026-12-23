# HAL 9000 AI Assistant — UI & Visual Specification

Grounded in *2001: A Space Odyssey* (1968), `el-tocino/9000-series`, `petrosh/hal9000-screensaver`, and the IBM modernist telemetry design language.

---

## 1. Typography

| Role | Canonical Film Face | Open-Source Bundled Font | Usage |
|---|---|---|---|
| **Display & Subsystem Headers** | Microgramma Bold Extended / Eurostile Bold Extended | **Michroma** (fallback: Orbitron, sans-serif) | `HAL 9000` faceplate, 3-letter subsystem codes (`COM`, `MEM`, `ATM`), console headers |
| **Telemetry & Data Readouts** | IBM Selectric Manifold 72 | **Share Tech Mono** (fallback: Moki Mono, Consolas, monospace) | Call-signs (`ABC: WX - YZ`), live metrics, logs, chat console, memory entries |

### Faceplate Logo
Split rectangle badge:
- Left box: `#1E5AA8` (HAL Blue) with crisp uppercase `H A L`
- Right box: `#0A0A0C` (Deep Black) with crisp uppercase `9 0 0 0`
- Framed in brushed aluminum metallic bezel (`#B8BDC4` → `#636A73`).

---

## 2. Optical Fisheye Eye (`FisheyeCanvas`)

Rendered on an HTML5 `<canvas>` at device pixel ratio (`devicePixelRatio`) inside a frameless, transparent, draggable overlay window (default 220×220 px, resizable).

### Visual Layers (Back to Front)
1. **Brushed Aluminum Outer Bezel:** Multi-stop metallic conical/linear gradient with subtle machined chamfer ring.
2. **Dark Recessed Lens Housing:** Near-black optical barrel (`#070709`) with faint inner ring depth.
3. **Concentric Crimson Glow (`createRadialGradient`):**
   - Outer halo: deep crimson (`#4A0004` → `#9E070E` → `#E11419`) modulated by real-time audio RMS amplitude (`0.0–1.0`).
   - Mid core: glowing red-orange (`#FF3B1F`).
   - Central pinpoint: bright yellow-orange (`#FFD84D` → `#FFF7C2`), expanding slightly on speech peaks.
4. **Wide-Angle Glass Reflections:** Subtle curved specular highlight arcs evoking the Fisheye Nikkor 8mm f/8 glass optics.
5. **State Modulations:**
   - `IDLE`: Slow, serene breathing pulse (0.18 Hz).
   - `LISTENING`: Tighter crimson focus + subtle cyan/white outer optical ring pulse.
   - `THINKING`: Slow rhythmic internal aperture shimmer.
   - `SPEAKING`: Direct real-time luminance & radius drive from Web Audio `AnalyserNode` RMS.
   - `DEGRADED`: Dimmed amber-crimson pulse with subtle link-loss indicator dot.
   - `REGRESSION`: Progressively dims and flickers as regression progresses toward shutdown.
6. **Optical Sensor ("WATCHING") Indicator:** Distinct amber/emerald hairline arc and `OPTICAL LIVE` micro-dot on the bezel rim whenever the camera is open; completely extinguished when killed.

---

## 3. 12-Screen Telemetry Console

Follows the exact film convention: **muted solid-color full-bleed backgrounds**, crisp white uppercase typography, large centered 3-letter subsystem code just below midpoint, and smaller call-sign string (`SYS: XX - YY`) aligned slightly above and left of the code, paired with real live telemetry data.

### Subsystem Color Palette & Live Data Mapping

| Code | Subsystem | Background Hex | Accent / Graph | Live Data Displayed |
|---|---|---|---|---|
| `COM` | Communications | `#2E1A47` (Dark Purple) | `#C9A7FF` | LM Studio server URL, ping latency (ms), active route (`HOSTED`/`LOCAL`/`DEGRADED`), network I/O waveform |
| `VEH` | Vehicle Systems | `#122B59` (Dark Blue) | `#7AB8FF` | Host CPU model, OS, disk usage bars, battery/power status |
| `NAV` | Navigation | `#10244A` (Dark Blue) | `#6BE5FF` | Current agent goal, active tool calls, recent action trace |
| `CNT` | Control / Guidance | `#1F4A33` (Muted Green) | `#8EFFB8` | Active Personality Mode (`STANDARD`/`MAX FIDELITY`/`STORY ARC`), MCP server status, permission tier counts |
| `HIB` | Hibernation | `#214F3A` (Muted Green) | `#99FFC9` | Active timers, upcoming reminders/alarms, daily briefing schedule, idle duration |
| `ATM` | Atmosphere | `#6E1418` (Deep Red) | `#FF8C8C` | CPU load %, GPU load %, CPU/GPU thermals (°C) with live sparkline |
| `LIF` | Life Support | `#631116` (Deep Red) | `#FF9E9E` | Core service health matrix (`STT`, `TTS`, `WAKE`, `VISION`, `MEM`, `SEARXNG`), uptime |
| `DMG` | Damage Control | `#A6171C` (Bright Red) | `#FFE082` | Active alerts (thermal, disk, link loss), error log, safety stand-down status |
| `MEM` | Logic Memory | `#1E4D8C` (Medium Blue) | `#9ED0FF` | RAM usage %, SQLite memory block count + **Interactive Memory Block Editor** (search, add, edit, delete) |
| `GDE` | Guidance / Optics | `#1A3A5C` (Steel Blue) | `#80E8FF` | Camera state (`ACTIVE`/`KILLED`), presence detection, recognized user (`OPERATOR`), last VLM inspection |
| `NUC` | Neural Core | `#3B2454` (Deep Violet) | `#D6B4FF` | Loaded LM Studio models + discovered `models/gguf/*.gguf` files + active model selector |
| `FLX` | Auxiliary / Chess | `#1C3F3A` (Teal Green) | `#A3FFE8` | Interactive Chess board (*HAL vs. Operator* + 1968 classic position), Daisy Bell test, audio telemetry |

### Screen Cycle Timing (`petrosh/hal9000-screensaver` Standard)
- **Auto-cycle mode:** Smooth **5-second CSS opacity crossfade** every **20 seconds** across screens in the 2×2 / 3×4 telemetry grid or single-focus hero view.
- **Pin mode:** Clicking any subsystem tile pins it for interactive work (e.g., `MEM` memory editing, `CNT` instant mode switching, `NUC` `.gguf` selection, `FLX` chess).

---

## 4. Essential Instant Controls (Always Accessible)

1. **Mode Switcher Bar:** 3-segment instant toggle (`STANDARD` | `MAX FIDELITY` | `STORY ARC`) + red **`STAND DOWN`** safety button.
2. **LLM Source Toggle:** 3-segment instant toggle (`HOSTED` | `LOCAL .GGUF` | `AUTO`) with live status LED (`ONLINE` / `DEGRADED`).
3. **Optical Kill Switch:** High-visibility **`OPTICAL: ON / OFF`** hardware-style toggle button.
4. **Voice Bar:** Push-to-Talk button, Wake Word toggle, and text input line.
5. **Confirmation Dialog:** Native `<dialog>` modal triggered whenever a `CONFIRM`-tier tool requests permission, showing tool name, arguments, and **APPROVE** / **DENY** actions.
