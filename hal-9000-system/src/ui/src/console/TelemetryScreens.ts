/**
 * 12-Screen Discovery One Telemetry Console + Interactive Pinned Subsystems (MEM, NUC, GDE, FLX, HIB, CNT).
 * Implements authentic solid-color palettes, 20-second cycle / 5-second fade timing, and real data.
 */

import type { DeviceSensorManager } from "../sensors/DeviceSensors";

export interface ScreenPayload {
  callsign: string;
  title: string;
  lines: string[];
  sparkline_cpu?: number[];
  sparkline_gpu?: number[];
  alerts?: Array<{ code: string; severity: string; message: string; timestamp: string }>;
}

export interface TelemetryPayload {
  screens?: Record<string, ScreenPayload>;
  client_devices?: any;
}

const SCREEN_ORDER = ["COM", "VEH", "NAV", "CNT", "HIB", "ATM", "LIF", "DMG", "MEM", "GDE", "NUC", "FLX"] as const;

export interface WorkbenchCallbacks {
  refreshState: () => Promise<void>;
  apiFetch: (path: string, init?: RequestInit) => Promise<any>;
  sendChat: (text: string, includeVision?: "screen" | "webcam" | null) => void;
  sensors: DeviceSensorManager;
  toggleOptical: () => Promise<void>;
}

export class TelemetryConsole {
  private gridEl: HTMLElement;
  private workbenchEl: HTMLElement;
  private unpinBtn: HTMLButtonElement;
  private cycleBtn: HTMLButtonElement;
  private callbacks: WorkbenchCallbacks;

  private pinnedCode: string | null = null;
  private autoCycle = true;
  private highlightIdx = 0;
  private cycleTimer: number | null = null;
  private latestScreens: Record<string, ScreenPayload> = {};
  private latestSnapshot: any = null;

  constructor(
    gridEl: HTMLElement,
    workbenchEl: HTMLElement,
    unpinBtn: HTMLButtonElement,
    cycleBtn: HTMLButtonElement,
    callbacks: WorkbenchCallbacks
  ) {
    this.gridEl = gridEl;
    this.workbenchEl = workbenchEl;
    this.unpinBtn = unpinBtn;
    this.cycleBtn = cycleBtn;
    this.callbacks = callbacks;

    this.unpinBtn.addEventListener("click", () => this.unpin());
    this.cycleBtn.addEventListener("click", () => {
      this.autoCycle = !this.autoCycle;
      this.cycleBtn.textContent = `AUTO-CYCLE: ${this.autoCycle ? "ON" : "OFF"}`;
      this.applyCycleHighlight();
    });

    this.buildEmptyGrid();
    this.startCycleLoop(20000);
  }

  private buildEmptyGrid(): void {
    this.gridEl.innerHTML = "";
    for (const code of SCREEN_ORDER) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "hal-screen";
      btn.dataset.code = code;
      btn.style.backgroundColor = `var(--scr-${code})`;
      btn.innerHTML = `
        <div class="hal-screen-top">
          <span class="scr-callsign">${code}: 00 - 00</span>
          <span class="scr-title">STANDBY</span>
        </div>
        <div class="hal-screen-code">${code}</div>
        <div class="hal-screen-lines"><div>INITIALIZING...</div></div>
      `;
      btn.addEventListener("click", () => void this.pinScreen(code));
      this.gridEl.appendChild(btn);
    }
    this.applyCycleHighlight();
  }

  private startCycleLoop(intervalMs: number): void {
    if (this.cycleTimer !== null) clearInterval(this.cycleTimer);
    this.cycleTimer = window.setInterval(() => {
      if (!this.autoCycle || this.pinnedCode) return;
      this.highlightIdx = (this.highlightIdx + 1) % SCREEN_ORDER.length;
      this.applyCycleHighlight();
    }, intervalMs);
  }

  private applyCycleHighlight(): void {
    const cards = this.gridEl.querySelectorAll<HTMLElement>(".hal-screen");
    cards.forEach((el, idx) => {
      el.classList.remove("cycle-dim", "cycle-highlight");
      if (!this.autoCycle) return;
      // Highlight a rotating quartet of 4 screens with smooth 5-second CSS fade transitions
      const active =
        idx === this.highlightIdx ||
        idx === (this.highlightIdx + 1) % SCREEN_ORDER.length ||
        idx === (this.highlightIdx + 2) % SCREEN_ORDER.length ||
        idx === (this.highlightIdx + 3) % SCREEN_ORDER.length;
      el.classList.add(active ? "cycle-highlight" : "cycle-dim");
    });
  }

  public updateTelemetry(telemetry: TelemetryPayload, snapshot?: any): void {
    if (snapshot) this.latestSnapshot = snapshot;
    const screens = telemetry?.screens;
    if (!screens) return;
    this.latestScreens = screens;

    for (const code of SCREEN_ORDER) {
      const data = screens[code];
      const el = this.gridEl.querySelector<HTMLElement>(`.hal-screen[data-code="${code}"]`);
      if (!data || !el) continue;

      const cs = el.querySelector(".scr-callsign");
      const ti = el.querySelector(".scr-title");
      const linesEl = el.querySelector(".hal-screen-lines");
      if (cs) cs.textContent = data.callsign;
      if (ti) ti.textContent = data.title;
      if (linesEl) {
        linesEl.innerHTML = data.lines.map((l) => `<div>${escapeHtml(l)}</div>`).join("");
        if (code === "ATM" && data.sparkline_cpu && data.sparkline_cpu.length > 1) {
          let cvs = el.querySelector<HTMLCanvasElement>(".sparkline-canvas");
          if (!cvs) {
            cvs = document.createElement("canvas");
            cvs.className = "sparkline-canvas";
            cvs.width = 180;
            cvs.height = 26;
            linesEl.appendChild(cvs);
          }
          drawSparkline(cvs, data.sparkline_cpu, "#ff9b9b");
        }
      }
    }
  }

  public unpin(): void {
    this.pinnedCode = null;
    this.workbenchEl.hidden = true;
    this.gridEl.hidden = false;
    this.unpinBtn.hidden = true;
  }

  public async pinScreen(code: string): Promise<void> {
    this.pinnedCode = code;
    this.gridEl.hidden = true;
    this.workbenchEl.hidden = false;
    this.unpinBtn.hidden = false;
    await this.renderWorkbench(code);
  }

  private async renderWorkbench(code: string): Promise<void> {
    const scr = this.latestScreens[code];
    this.workbenchEl.innerHTML = "";

    const header = document.createElement("div");
    header.className = "wb-header";
    header.innerHTML = `
      <div>
        <strong>${code} — ${escapeHtml(scr?.title || "SUBSYSTEM")}</strong>
        <div class="mono" style="font-size:11px;color:#9aa3b2">${escapeHtml(scr?.callsign || "")}</div>
      </div>
      <span class="mono" style="font-size:11px;color:#ffd84d">PINNED INTERACTIVE CONSOLE</span>
    `;
    this.workbenchEl.appendChild(header);

    if (code === "MEM") {
      await this.renderMemoryEditor();
      return;
    }
    if (code === "NUC") {
      await this.renderNeuralCorePanel();
      return;
    }
    if (code === "GDE") {
      this.renderOpticalPanel();
      return;
    }
    if (code === "FLX") {
      await this.renderChessPanel();
      return;
    }
    if (code === "HIB") {
      await this.renderTimersPanel();
      return;
    }

    // Generic detailed readout for COM / VEH / NAV / CNT / ATM / LIF / DMG
    const pre = document.createElement("pre");
    pre.className = "mono";
    pre.style.margin = "0";
    pre.style.whiteSpace = "pre-wrap";
    const lines = scr?.lines || ["NO DATA"];
    pre.textContent = lines.join("\n");
    this.workbenchEl.appendChild(pre);

    if (code === "CNT" && this.latestSnapshot) {
      const box = document.createElement("div");
      box.className = "mono";
      box.style.fontSize = "12px";
      box.innerHTML = `
        <p><strong>MCP Servers Connected:</strong> ${escapeHtml((this.latestSnapshot.mcp?.connected_servers || []).join(", ") || "None (add servers in config/hal.config.yaml)")}</p>
        <p><strong>v2 Disabled Plugin Slots (inactive in v1):</strong></p>
        <ul>
          ${(this.latestSnapshot.plugins_v2 || [])
            .map((p: any) => `<li>${escapeHtml(p.name)}: ENABLED=${p.enabled} — ${escapeHtml(p.note)}</li>`)
            .join("")}
        </ul>
      `;
      this.workbenchEl.appendChild(box);
    }
  }

  private async renderMemoryEditor(): Promise<void> {
    const data = await this.callbacks.apiFetch("/api/memories");
    const items: any[] = data.items || [];
    const currentName = this.latestSnapshot?.user_name || "Operator";

    const profRow = document.createElement("div");
    profRow.className = "wb-row";
    profRow.innerHTML = `
      <label class="mono" for="mem-username">OPERATOR NAME:</label>
      <input id="mem-username" class="wb-input" value="${escapeAttr(currentName)}" />
      <button type="button" id="btn-save-name" class="btn-control">UPDATE NAME</button>
    `;
    this.workbenchEl.appendChild(profRow);

    const addRow = document.createElement("div");
    addRow.className = "wb-row";
    addRow.innerHTML = `
      <select id="mem-cat" class="wb-select">
        <option value="fact">FACT</option>
        <option value="preference">PREFERENCE</option>
        <option value="note">NOTE</option>
        <option value="summary">SUMMARY</option>
      </select>
      <input id="mem-new-text" class="wb-input" placeholder="Add new memory block to HAL's Logic Memory Center..." />
      <button type="button" id="btn-add-mem" class="btn-control btn-approve">ADD BLOCK</button>
    `;
    this.workbenchEl.appendChild(addRow);

    const list = document.createElement("div");
    list.className = "mem-list";
    if (items.length === 0) {
      list.innerHTML = `<div class="mono" style="color:#9aa3b2">No memory blocks stored yet. Tell HAL "remember that..." or add one above.</div>`;
    } else {
      for (const m of items) {
        const row = document.createElement("div");
        row.className = "mem-item";
        row.innerHTML = `
          <div>
            <div class="mem-meta">${escapeHtml(m.id)} · ${escapeHtml(m.category.toUpperCase())}</div>
            <div>${escapeHtml(m.content)}</div>
          </div>
          <div class="wb-row">
            <button type="button" class="btn-mini btn-edit-mem" data-id="${escapeAttr(m.id)}">EDIT</button>
            <button type="button" class="btn-mini btn-danger btn-del-mem" data-id="${escapeAttr(m.id)}">DEL</button>
          </div>
        `;
        list.appendChild(row);
      }
    }
    this.workbenchEl.appendChild(list);

    this.workbenchEl.querySelector("#btn-save-name")?.addEventListener("click", async () => {
      const inp = this.workbenchEl.querySelector<HTMLInputElement>("#mem-username");
      if (!inp) return;
      await this.callbacks.apiFetch("/api/profile", {
        method: "POST",
        body: JSON.stringify({ user_name: inp.value }),
      });
      await this.callbacks.refreshState();
      await this.renderWorkbench("MEM");
    });

    this.workbenchEl.querySelector("#btn-add-mem")?.addEventListener("click", async () => {
      const inp = this.workbenchEl.querySelector<HTMLInputElement>("#mem-new-text");
      const cat = this.workbenchEl.querySelector<HTMLSelectElement>("#mem-cat");
      if (!inp || !inp.value.trim()) return;
      await this.callbacks.apiFetch("/api/memories", {
        method: "POST",
        body: JSON.stringify({ content: inp.value.trim(), category: cat?.value || "fact" }),
      });
      await this.renderWorkbench("MEM");
    });

    this.workbenchEl.querySelectorAll<HTMLButtonElement>(".btn-del-mem").forEach((b) => {
      b.addEventListener("click", async () => {
        const id = b.dataset.id;
        if (!id) return;
        await this.callbacks.apiFetch(`/api/memories/${id}`, { method: "DELETE" });
        await this.renderWorkbench("MEM");
      });
    });

    this.workbenchEl.querySelectorAll<HTMLButtonElement>(".btn-edit-mem").forEach((b) => {
      b.addEventListener("click", async () => {
        const id = b.dataset.id;
        const cur = items.find((x) => x.id === id);
        if (!id || !cur) return;
        const updated = window.prompt("Edit HAL Memory Block:", cur.content);
        if (updated === null || !updated.trim()) return;
        await this.callbacks.apiFetch(`/api/memories/${id}`, {
          method: "PUT",
          body: JSON.stringify({ content: updated.trim() }),
        });
        await this.renderWorkbench("MEM");
      });
    });
  }

  private async renderNeuralCorePanel(): Promise<void> {
    const llm = await this.callbacks.apiFetch("/api/llm");
    const ggufs: any[] = llm.local_gguf_files || [];
    const hostedModels: string[] = llm.hosted_models || [];
    const loadedModels: string[] = llm.hosted_loaded_models || [];
    const loadedSet = new Set(loadedModels);
    const configuredModel: string = llm.configured_chat_model || "auto";

    const orderedModels = [
      ...loadedModels,
      ...hostedModels.filter((m) => !loadedSet.has(m)),
    ];

    const statusLine = llm.hosted_online
      ? `ONLINE (${llm.hosted_latency_ms ?? "--"} ms · ${loadedModels.length} loaded / ${hostedModels.length} available)`
      : `OFFLINE${llm.hosted_error ? ` — ${llm.hosted_error}` : ""}`;

    const container = document.createElement("div");
    container.className = "mono";
    container.style.display = "flex";
    container.style.flexDirection = "column";
    container.style.gap = "10px";
    container.innerHTML = `
      <div>EFFECTIVE BACKEND: <strong>${escapeHtml((llm.effective_backend || "degraded").toUpperCase())}</strong> · LM STUDIO: <strong style="color:${llm.hosted_online ? "#7dffb3" : "#ff8585"}">${escapeHtml(statusLine)}</strong></div>
      <div class="wb-row">
        <label for="nuc-lm-url">LM STUDIO URL:</label>
        <input id="nuc-lm-url" class="wb-input" placeholder="http://127.0.0.1:1234/v1" value="${escapeAttr(llm.hosted_base_url || "")}" />
        <button type="button" id="btn-save-lm" class="btn-control">CONNECT &amp; SAVE</button>
      </div>
      <div class="wb-row">
        <label for="nuc-lm-model">HOSTED MODEL:</label>
        <select id="nuc-lm-model" class="wb-select">
          <option value="auto" ${configuredModel === "auto" ? "selected" : ""}>AUTO (PREFER LOADED)${llm.chat_model ? ` — ${escapeHtml(llm.chat_model)}` : ""}</option>
          ${orderedModels
            .map(
              (m) =>
                `<option value="${escapeAttr(m)}" ${m === configuredModel ? "selected" : ""}>${loadedSet.has(m) ? "[LOADED] " : ""}${escapeHtml(m)}</option>`
            )
            .join("")}
        </select>
      </div>
      <div style="font-size:11px;color:#9aa3b2">
        ACTIVE CHAT: ${escapeHtml(llm.chat_model || "NONE")} · VISION: ${escapeHtml(llm.vision_model || "NONE")}
        ${loadedModels.length ? ` · LOADED IN VRAM: ${escapeHtml(loadedModels.join(", "))}` : ""}
      </div>
      <div class="wb-row">
        <label for="nuc-gguf-sel">LOCAL .GGUF DROP FOLDER (${escapeHtml(llm.gguf_dir || "models/gguf")}):</label>
        <select id="nuc-gguf-sel" class="wb-select">
          ${
            ggufs.length
              ? ggufs
                  .map(
                    (g) =>
                      `<option value="${escapeAttr(g.filename)}" ${
                        g.filename === llm.selected_local_gguf ? "selected" : ""
                      }>${escapeHtml(g.filename)} (${g.size_mb} MB)</option>`
                  )
                  .join("")
              : `<option value="">-- Drop .gguf files into models/gguf/ --</option>`
          }
        </select>
        <button type="button" id="btn-rescan-gguf" class="btn-control">RESCAN FOLDER</button>
      </div>
      <div style="font-size:11px;color:#9aa3b2">
        LOCAL RUNNER: ${llm.local_runner_available ? "READY" : "Drop llama-server.exe into bin/ or install optional 'local-llm' extra"}
        ${llm.last_local_error ? ` · ${escapeHtml(llm.last_local_error)}` : ""}
      </div>
    `;
    this.workbenchEl.appendChild(container);

    this.workbenchEl.querySelector("#btn-save-lm")?.addEventListener("click", async () => {
      const urlInp = this.workbenchEl.querySelector<HTMLInputElement>("#nuc-lm-url");
      const modelSel = this.workbenchEl.querySelector<HTMLSelectElement>("#nuc-lm-model");
      const ggufSel = this.workbenchEl.querySelector<HTMLSelectElement>("#nuc-gguf-sel");
      await this.callbacks.apiFetch("/api/llm", {
        method: "POST",
        body: JSON.stringify({
          hosted_base_url: urlInp?.value,
          hosted_model: modelSel?.value || "auto",
          local_gguf: ggufSel?.value || "",
        }),
      });
      await this.callbacks.refreshState();
      await this.renderWorkbench("NUC");
    });

    this.workbenchEl.querySelector("#btn-rescan-gguf")?.addEventListener("click", async () => {
      await this.renderWorkbench("NUC");
    });
  }

  private renderOpticalPanel(): void {
    const v = this.latestSnapshot?.vision || {};
    const dev = this.callbacks.sensors.getSnapshot();
    const div = document.createElement("div");
    div.className = "mono";
    div.style.display = "flex";
    div.style.flexDirection = "column";
    div.style.gap = "10px";

    const camList = dev.cameras.length
      ? dev.cameras.map((c) => `<li>${escapeHtml(c.label)}</li>`).join("")
      : "<li>No cameras enumerated yet (grant camera permission over HTTPS)</li>";
    const micList = dev.mics.length
      ? dev.mics.map((m) => `<li>${escapeHtml(m.label)}</li>`).join("")
      : "<li>No microphones enumerated yet</li>";

    div.innerHTML = `
      <div>ACTIVE DEVICE: <strong>${escapeHtml(dev.device_name)} (${escapeHtml(dev.platform)})</strong> · HTTPS SECURE: <strong>${dev.secure_context ? "YES" : "NO"}</strong></div>
      <div>OPTICAL STATE: <strong>${dev.camera_live ? `DEVICE CAMERA LIVE (${dev.facing_mode.toUpperCase()})` : v.watching ? "HOST CAMERA LIVE" : "DISENGAGED (KILLED)"}</strong></div>
      <video id="gde-cam-preview" class="cam-preview" muted playsinline autoplay ${dev.camera_live ? "" : "hidden"}></video>
      <div class="wb-row">
        <button type="button" id="btn-gde-toggle-cam" class="btn-control ${dev.camera_live ? "optical-on" : "optical-off"}">
          ${dev.camera_live ? "KILL DEVICE CAMERA" : "ENABLE DEVICE CAMERA"}
        </button>
        <button type="button" id="btn-gde-flip-cam" class="btn-control">FLIP FRONT / REAR</button>
        <button type="button" id="btn-gde-grant" class="btn-control btn-approve">GRANT MIC &amp; SENSORS</button>
        <button type="button" id="btn-gde-gps" class="btn-control">ENABLE GPS</button>
      </div>
      <div class="wb-row">
        <button type="button" id="btn-vlm-cam" class="btn-control">INSPECT VIA DEVICE CAM (VLM)</button>
        <button type="button" id="btn-vlm-screen" class="btn-control">INSPECT HOST SCREEN (VLM)</button>
        <button type="button" id="btn-enroll-face" class="btn-control">ENROLL HOST FACE</button>
      </div>
      <div class="sensor-grid">
        <div class="sensor-card">
          <strong>MICROPHONE (${escapeHtml(dev.mic_permission.toUpperCase())})</strong>
          <div>LEVEL: ${dev.mic_level_pct}%</div>
          <div class="vu-track"><div class="vu-fill" style="inline-size:${dev.mic_level_pct}%"></div></div>
        </div>
        <div class="sensor-card">
          <strong>BATTERY</strong>
          <div>${dev.battery.level_pct !== undefined ? `${dev.battery.level_pct}% (${dev.battery.charging ? "CHARGING" : "BATTERY"})` : "NOT EXPOSED BY OS"}</div>
        </div>
        <div class="sensor-card">
          <strong>GYROSCOPE</strong>
          <div>${dev.orientation.alpha !== undefined ? `HDG ${dev.orientation.alpha}° · P ${dev.orientation.beta}° · R ${dev.orientation.gamma}°` : "TAP GRANT SENSORS"}</div>
        </div>
        <div class="sensor-card">
          <strong>ACCELEROMETER</strong>
          <div>${dev.motion.magnitude !== undefined ? `${dev.motion.magnitude} m/s²` : "STANDBY"}</div>
        </div>
        <div class="sensor-card">
          <strong>NETWORK</strong>
          <div>${escapeHtml((dev.network.effective_type || "LAN").toUpperCase())} ${dev.network.downlink_mbps ? `${dev.network.downlink_mbps} Mbps` : ""}</div>
        </div>
        <div class="sensor-card">
          <strong>GEOLOCATION</strong>
          <div>${dev.geolocation.lat !== undefined ? `${dev.geolocation.lat}, ${dev.geolocation.lon}` : "OPT-IN (OFF)"}</div>
        </div>
      </div>
      <div><strong>DETECTED CAMERAS (${dev.cameras.length}):</strong><ul style="margin:4px 0 0;padding-inline-start:18px">${camList}</ul></div>
      <div><strong>DETECTED MICROPHONES (${dev.mics.length}):</strong><ul style="margin:4px 0 0;padding-inline-start:18px">${micList}</ul></div>
      <div id="gde-msg" style="color:#ffd84d"></div>
    `;
    this.workbenchEl.appendChild(div);

    const preview = this.workbenchEl.querySelector<HTMLVideoElement>("#gde-cam-preview");
    if (preview) this.callbacks.sensors.attachPreviewVideo(preview);

    this.workbenchEl.querySelector("#btn-gde-toggle-cam")?.addEventListener("click", async () => {
      await this.callbacks.toggleOptical();
      await this.renderWorkbench("GDE");
    });
    this.workbenchEl.querySelector("#btn-gde-flip-cam")?.addEventListener("click", async () => {
      const res = await this.callbacks.sensors.flipCamera();
      const msg = this.workbenchEl.querySelector("#gde-msg");
      if (!res.ok && msg) msg.textContent = res.error || "Unable to flip camera";
      await this.renderWorkbench("GDE");
    });
    this.workbenchEl.querySelector("#btn-gde-grant")?.addEventListener("click", async () => {
      const res = await this.callbacks.sensors.requestAllDevicePermissions();
      const msg = this.workbenchEl.querySelector("#gde-msg");
      if (msg) msg.textContent = res.messages.join(" ");
      await this.renderWorkbench("GDE");
    });
    this.workbenchEl.querySelector("#btn-gde-gps")?.addEventListener("click", () => {
      this.callbacks.sensors.requestGeolocation();
      const msg = this.workbenchEl.querySelector("#gde-msg");
      if (msg) msg.textContent = "Requested GPS coordinates from device.";
    });
    this.workbenchEl.querySelector("#btn-enroll-face")?.addEventListener("click", async () => {
      const res = await this.callbacks.apiFetch("/api/vision/enroll", { method: "POST" });
      const msg = this.workbenchEl.querySelector("#gde-msg");
      if (msg) msg.textContent = res.message || "";
      await this.callbacks.refreshState();
    });
    this.workbenchEl.querySelector("#btn-vlm-screen")?.addEventListener("click", () => {
      this.callbacks.sendChat("HAL, describe what is currently on my screen.", "screen");
    });
    this.workbenchEl.querySelector("#btn-vlm-cam")?.addEventListener("click", () => {
      this.callbacks.sendChat("HAL, look at this through my device camera and describe what you see.", "webcam");
    });
  }

  private async renderChessPanel(): Promise<void> {
    const st = await this.callbacks.apiFetch("/api/chess");
    const div = document.createElement("div");
    div.className = "mono";
    div.style.display = "flex";
    div.style.flexDirection = "column";
    div.style.gap = "10px";
    div.innerHTML = `
      <div>STATUS: <strong>${escapeHtml(st.status)}</strong> · TURN: ${escapeHtml((st.turn || "").toUpperCase())}</div>
      <pre class="chess-board-pre">${escapeHtml(st.ascii || "")}</pre>
      <div class="wb-row">
        <input id="chess-move-inp" class="wb-input" placeholder="Enter move (e.g. e4, Nf3, Qxf6)..." />
        <button type="button" id="btn-chess-move" class="btn-control btn-approve">PLAY MOVE</button>
        <button type="button" id="btn-chess-new" class="btn-control">NEW GAME</button>
        <button type="button" id="btn-chess-1968" class="btn-control btn-warn">LOAD 1968 FILM GAME</button>
      </div>
      <div id="chess-commentary" style="color:#a3ffe8">${escapeHtml(st.commentary || "")}</div>
    `;
    this.workbenchEl.appendChild(div);

    this.workbenchEl.querySelector("#btn-chess-move")?.addEventListener("click", async () => {
      const inp = this.workbenchEl.querySelector<HTMLInputElement>("#chess-move-inp");
      if (!inp || !inp.value.trim()) return;
      await this.callbacks.apiFetch("/api/chess", {
        method: "POST",
        body: JSON.stringify({ action: "move", move: inp.value.trim() }),
      });
      await this.renderWorkbench("FLX");
    });
    this.workbenchEl.querySelector("#btn-chess-new")?.addEventListener("click", async () => {
      await this.callbacks.apiFetch("/api/chess", { method: "POST", body: JSON.stringify({ action: "new" }) });
      await this.renderWorkbench("FLX");
    });
    this.workbenchEl.querySelector("#btn-chess-1968")?.addEventListener("click", async () => {
      await this.callbacks.apiFetch("/api/chess", { method: "POST", body: JSON.stringify({ action: "film_1968" }) });
      await this.renderWorkbench("FLX");
    });
  }

  private async renderTimersPanel(): Promise<void> {
    const data = await this.callbacks.apiFetch("/api/timers");
    const timers: any[] = data.timers || [];
    const div = document.createElement("div");
    div.className = "mono";
    div.style.display = "flex";
    div.style.flexDirection = "column";
    div.style.gap = "10px";
    div.innerHTML = `
      <div class="wb-row">
        <input id="tmr-label" class="wb-input" placeholder="Timer / Reminder label..." />
        <input id="tmr-secs" type="number" class="wb-input" style="max-inline-size:120px" value="60" min="5" />
        <button type="button" id="btn-add-tmr" class="btn-control btn-approve">SET TIMER (SEC)</button>
      </div>
      <div class="mem-list">
        ${
          timers.length
            ? timers
                .map(
                  (t) => `<div class="mem-item">
                    <div><strong>${escapeHtml(t.label)}</strong> · ${t.remaining_seconds}s remaining (${escapeHtml(t.id)})</div>
                    <button type="button" class="btn-mini btn-danger btn-del-tmr" data-id="${escapeAttr(t.id)}">CANCEL</button>
                  </div>`
                )
                .join("")
            : `<div style="color:#9aa3b2">No active timers scheduled.</div>`
        }
      </div>
    `;
    this.workbenchEl.appendChild(div);

    this.workbenchEl.querySelector("#btn-add-tmr")?.addEventListener("click", async () => {
      const label = this.workbenchEl.querySelector<HTMLInputElement>("#tmr-label")?.value || "Timer";
      const secs = Number(this.workbenchEl.querySelector<HTMLInputElement>("#tmr-secs")?.value || 60);
      await this.callbacks.apiFetch("/api/timers", {
        method: "POST",
        body: JSON.stringify({ label, seconds: secs, kind: "timer" }),
      });
      await this.renderWorkbench("HIB");
    });
    this.workbenchEl.querySelectorAll<HTMLButtonElement>(".btn-del-tmr").forEach((b) => {
      b.addEventListener("click", async () => {
        if (!b.dataset.id) return;
        await this.callbacks.apiFetch(`/api/timers/${b.dataset.id}`, { method: "DELETE" });
        await this.renderWorkbench("HIB");
      });
    });
  }
}

function drawSparkline(canvas: HTMLCanvasElement, values: number[], color: string): void {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  values.forEach((v, i) => {
    const x = (i / Math.max(1, values.length - 1)) * w;
    const y = h - (Math.max(0, Math.min(100, v)) / 100) * (h - 4) - 2;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();
}

function escapeHtml(str: string): string {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escapeAttr(str: string): string {
  return escapeHtml(str).replace(/'/g, "&#39;");
}
