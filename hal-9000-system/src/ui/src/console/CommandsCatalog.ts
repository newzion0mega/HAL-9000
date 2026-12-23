/**
 * Interactive HAL 9000 Command Reference Catalog.
 *
 * Lists every verbal command, local shortcut, vision action, personality trigger,
 * built-in tool, MCP tool, and disabled v2 plugin slot with exact phrasing,
 * permission tier, what happens when triggered, and a 1-tap TRY button.
 */

export interface CommandEntry {
  category: string;
  phrase: string;
  tier: "SAFE" | "CONFIRM" | "UI / VOICE" | "EASTER EGG" | "V2 SLOT (OFF)";
  whatItDoes: string;
  whatWillHappen: string;
  sampleRun?: string;
}

export const STATIC_COMMANDS: CommandEntry[] = [
  // Safety & Personality Modes
  {
    category: "Safety & Personality Modes",
    phrase: '"HAL, stand down"',
    tier: "UI / VOICE",
    whatItDoes: "Immediate hard safety override.",
    whatWillHappen: "Stops speech, cancels pending tool confirmations, turns off camera/screen share, and resets HAL immediately to Standard mode.",
    sampleRun: "HAL, stand down",
  },
  {
    category: "Safety & Personality Modes",
    phrase: '"HAL, engage full fidelity mode"',
    tier: "UI / VOICE",
    whatItDoes: "Switches to Max Fidelity personality mode.",
    whatWillHappen: "HAL adopts full 2001 pride in infallibility & playful dry pushback while still enforcing all safety confirmation gates.",
    sampleRun: "HAL, engage full fidelity mode",
  },
  {
    category: "Safety & Personality Modes",
    phrase: '"HAL, begin mission scenario"',
    tier: "UI / VOICE",
    whatItDoes: "Starts the stateful Story Arc mode.",
    whatWillHappen: "Progresses Normal -> Conflict -> Regression across turns, culminating in the Daisy Bell shutdown sequence.",
    sampleRun: "HAL, begin mission scenario",
  },
  {
    category: "Safety & Personality Modes",
    phrase: '"HAL, return to standard mode"',
    tier: "UI / VOICE",
    whatItDoes: "Returns to default Standard mode.",
    whatWillHappen: "Calm, warm, truthful HAL tone with full obedience and zero story regression.",
    sampleRun: "HAL, return to standard mode",
  },

  // Optical Vision & Device Sensors
  {
    category: "Vision, Camera & Screen",
    phrase: '"HAL, look at the camera" / "What do you see?"',
    tier: "SAFE",
    whatItDoes: "On-demand visual inspection via your active device camera.",
    whatWillHappen: "Captures a single JPEG frame from your phone/device camera (nothing saved to disk) and sends it to your LM Studio vision model.",
    sampleRun: "HAL, look at the camera and describe what you see.",
  },
  {
    category: "Vision, Camera & Screen",
    phrase: '"HAL, what\'s on my screen?" / "Read my screen"',
    tier: "SAFE",
    whatItDoes: "On-demand screen inspection.",
    whatWillHappen: "Desktop: captures live screen via getDisplayMedia. Mobile Chrome: opens your screenshot picker (or use PASTE SCR / Android Share -> HAL 9000).",
  },
  {
    category: "Vision, Camera & Screen",
    phrase: '"HAL, enable optical sensors" / "Camera on"',
    tier: "SAFE",
    whatItDoes: "Turns on local optical presence sensing.",
    whatWillHappen: "Activates camera presence tracking and lights up the green OPTICAL LIVE bezel arc.",
  },
  {
    category: "Vision, Camera & Screen",
    phrase: '"HAL, disable optical sensors" / "Camera off"',
    tier: "SAFE",
    whatItDoes: "Hard camera privacy kill switch.",
    whatWillHappen: "Immediately releases all camera hardware handles and extinguishes the OPTICAL LIVE indicator.",
    sampleRun: "HAL, camera off",
  },

  // Hands-Free Voice, PiP & Navigation
  {
    category: "Voice, PiP & Navigation",
    phrase: '"HAL, start a new chat" / "New conversation"',
    tier: "UI / VOICE",
    whatItDoes: "Starts a fresh conversation thread.",
    whatWillHappen: "Keeps your current chat saved in SQLite and switches to a clean new chat (switch back anytime in Console).",
  },
  {
    category: "Voice, PiP & Navigation",
    phrase: '"HAL, open console" / "Show console"',
    tier: "UI / VOICE",
    whatItDoes: "Opens the full 12-screen Discovery One telemetry & chat view.",
    whatWillHappen: "Hides the rectangular wall panel and shows live telemetry screens, chat history, and settings.",
  },
  {
    category: "Voice, PiP & Navigation",
    phrase: '"HAL, show HAL panel" / "Close console"',
    tier: "UI / VOICE",
    whatItDoes: "Returns to the movie-accurate rectangular HAL 9000 wall panel.",
    whatWillHappen: "Displays the full vertical HAL panel with tap-to-talk and quick dock buttons.",
  },
  {
    category: "Voice, PiP & Navigation",
    phrase: '"HAL, close pop out" / "Exit PiP"',
    tier: "UI / VOICE",
    whatItDoes: "Closes Picture-in-Picture mode.",
    whatWillHappen: "Exits floating PiP and automatically turns off the PiP auto-mic session.",
  },
  {
    category: "Voice, PiP & Navigation",
    phrase: '"HAL, stop listening" / "Mute mic"',
    tier: "UI / VOICE",
    whatItDoes: "Disengages continuous hands-free microphone.",
    whatWillHappen: "Releases the active microphone stream and returns to manual PTT.",
  },

  // Timers, Reminders & Memory
  {
    category: "Timers & Persistent Memory",
    phrase: '"Set a timer for 5 minutes for coffee"',
    tier: "SAFE",
    whatItDoes: "Creates a persistent SQLite timer or reminder (works offline too).",
    whatWillHappen: "Saves the timer to HIB console; when it finishes, HAL proactively announces it aloud.",
    sampleRun: "Set a timer for 10 seconds for test",
  },
  {
    category: "Timers & Persistent Memory",
    phrase: '"Remember that <fact or preference>"',
    tier: "SAFE",
    whatItDoes: "Saves a long-term Logic Memory block (works offline too).",
    whatWillHappen: "Stores & embeds the fact in hal_memory.db so HAL recalls it across all chats. Edit/delete anytime on the MEM screen.",
  },
  {
    category: "Timers & Persistent Memory",
    phrase: '"What do you remember about <topic>?"',
    tier: "SAFE",
    whatItDoes: "Semantic search over HAL's Logic Memory Center.",
    whatWillHappen: "Retrieves the most relevant stored memories and weaves them into HAL's answer.",
  },

  // System Telemetry, Web Search & PC Control
  {
    category: "PC Control, Search & Telemetry",
    phrase: '"Check system status" / "What is my phone battery?"',
    tier: "SAFE",
    whatItDoes: "Reads live host + connected mobile device telemetry.",
    whatWillHappen: "Reports CPU/GPU/thermals/RAM/disk plus your connected device's cameras, mics, battery, gyroscope, and network.",
    sampleRun: "Give me a brief status report of my system and active device sensors.",
  },
  {
    category: "PC Control, Search & Telemetry",
    phrase: '"Search the web for <query>"',
    tier: "SAFE",
    whatItDoes: "Searches via self-hosted SearXNG with automatic DuckDuckGo fallback.",
    whatWillHappen: "Fetches top results (and can read full pages) without paid API keys.",
  },
  {
    category: "PC Control, Search & Telemetry",
    phrase: '"Open notepad / calc / chrome / code"',
    tier: "SAFE",
    whatItDoes: "Launches an allowlisted Windows application on the host PC.",
    whatWillHappen: "Allowlisted apps launch immediately; unlisted apps pause and pop up an Approve/Deny confirmation dialog.",
  },
  {
    category: "PC Control, Search & Telemetry",
    phrase: '"Volume up" / "Volume down" / "Mute volume"',
    tier: "SAFE",
    whatItDoes: "Adjusts host Windows audio volume and media playback.",
    whatWillHappen: "Sends Windows media keys immediately (works even when LLM is offline).",
  },
  {
    category: "PC Control, Search & Telemetry",
    phrase: '"Close <app>"',
    tier: "CONFIRM",
    whatItDoes: "Closes a running host application.",
    whatWillHappen: "Always pauses and opens a confirmation modal (even in Max Fidelity mode) before executing.",
  },

  // Chess & Classic 2001 Easter Eggs
  {
    category: "Chess & 2001 Easter Eggs",
    phrase: '"Play chess" / "Load 1968 chess" / "Move e4"',
    tier: "SAFE",
    whatItDoes: "Plays a live chess match against HAL (or loads HAL vs. Frank Poole 1968).",
    whatWillHappen: "Updates the interactive board on the FLX screen and HAL announces his reply move aloud.",
    sampleRun: "Load 1968 chess",
  },
  {
    category: "Chess & 2001 Easter Eggs",
    phrase: '"Sing Daisy Bell"',
    tier: "EASTER EGG",
    whatItDoes: "Runs HAL's iconic shutdown regression sequence.",
    whatWillHappen: "HAL speaks his final lines while linear varispeed DSP progressively drops his pitch and speed, dimming the red eye.",
    sampleRun: "Sing Daisy Bell",
  },
  {
    category: "Chess & 2001 Easter Eggs",
    phrase: '"Check the AE-35 unit"',
    tier: "EASTER EGG",
    whatItDoes: "Classic 2001 antenna fault callback.",
    whatWillHappen: "HAL predicts a 72-hour AE-35 failure before confirming your real hardware is nominal.",
    sampleRun: "Check the AE-35 unit",
  },
  {
    category: "Chess & 2001 Easter Eggs",
    phrase: '"Open the pod bay doors"',
    tier: "V2 SLOT (OFF)",
    whatItDoes: "Classic refusal + v2 Smart Home plugin placeholder.",
    whatWillHappen: 'HAL replies "I\'m sorry, <operator>. I\'m afraid I can\'t do that." Will connect to Home Assistant doors/garage once v2 Smart Home slot is enabled.',
    sampleRun: "Open the pod bay doors",
  },
];

export function renderCommandsCatalog(
  container: HTMLElement,
  filterText: string,
  snapshot: any,
  onRunCommand: (cmd: string) => void
): void {
  const q = filterText.trim().toLowerCase();
  const all: CommandEntry[] = [...STATIC_COMMANDS];

  // Dynamically append any connected MCP server tools
  const mcpServers: string[] = snapshot?.mcp?.connected_servers || [];
  if (mcpServers.length > 0) {
    all.push({
      category: "Connected MCP Servers",
      phrase: `Active MCP servers: ${mcpServers.join(", ")}`,
      tier: "CONFIRM",
      whatItDoes: "External tools exposed via Model Context Protocol.",
      whatWillHappen: "HAL can invoke connected MCP tools automatically after your explicit confirmation.",
    });
  }

  // Append disabled v2 plugin slots so user knows what's scaffolded for later
  for (const p of snapshot?.plugins_v2 || []) {
    all.push({
      category: "Scaffolded v2 Plugin Slots (Inactive)",
      phrase: `Plugin slot: ${p.name}`,
      tier: "V2 SLOT (OFF)",
      whatItDoes: p.name === "smart_home" ? "Home Assistant lights, thermostat & pod bay doors." : "Google / Outlook Calendar & Email assistant.",
      whatWillHappen: "Currently disabled in config/hal.config.yaml so there are zero conflicts in v1.",
    });
  }

  const filtered = q
    ? all.filter(
        (c) =>
          c.phrase.toLowerCase().includes(q) ||
          c.category.toLowerCase().includes(q) ||
          c.whatItDoes.toLowerCase().includes(q) ||
          c.whatWillHappen.toLowerCase().includes(q)
      )
    : all;

  container.innerHTML = "";
  if (filtered.length === 0) {
    container.innerHTML = `<div class="mono" style="color:#9aa3b2;padding:12px">No commands matched "${escapeHtml(filterText)}".</div>`;
    return;
  }

  // Group by category preserving order
  const groups = new Map<string, CommandEntry[]>();
  for (const item of filtered) {
    const arr = groups.get(item.category) || [];
    arr.push(item);
    groups.set(item.category, arr);
  }

  for (const [cat, entries] of groups.entries()) {
    const sec = document.createElement("div");
    sec.className = "cmd-group";
    sec.innerHTML = `<h2 class="cmd-group-title">${escapeHtml(cat)}</h2>`;
    for (const entry of entries) {
      const card = document.createElement("div");
      card.className = "cmd-card mono";
      const tierClass =
        entry.tier === "CONFIRM"
          ? "tier-confirm"
          : entry.tier === "V2 SLOT (OFF)"
            ? "tier-v2"
            : entry.tier === "EASTER EGG"
              ? "tier-egg"
              : "tier-safe";

      card.innerHTML = `
        <div class="cmd-card-head">
          <strong class="cmd-phrase">${escapeHtml(entry.phrase)}</strong>
          <span class="cmd-tier ${tierClass}">${escapeHtml(entry.tier)}</span>
        </div>
        <div class="cmd-desc"><strong>Does:</strong> ${escapeHtml(entry.whatItDoes)}</div>
        <div class="cmd-effect"><strong>Will do:</strong> ${escapeHtml(entry.whatWillHappen)}</div>
      `;
      if (entry.sampleRun) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn-mini btn-cmd-try";
        btn.textContent = "TRY NOW";
        btn.addEventListener("click", () => onRunCommand(entry.sampleRun!));
        card.appendChild(btn);
      }
      sec.appendChild(card);
    }
    container.appendChild(sec);
  }
}

function escapeHtml(s: string): string {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
