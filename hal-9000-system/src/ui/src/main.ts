import "./styles.css";
import { HALAudioPlayer } from "./audio/AudioPlayer";
import { ContinuousVoiceEngine, ContinuousVoiceState } from "./audio/ContinuousVoice";
import { renderCommandsCatalog } from "./console/CommandsCatalog";
import { TelemetryConsole } from "./console/TelemetryScreens";
import { EyeState, FisheyeCanvas } from "./eye/FisheyeCanvas";
import { HALPanelCanvas } from "./eye/HALPanelCanvas";
import { HALPipPopout } from "./eye/PipPopout";
import { DeviceSensorManager } from "./sensors/DeviceSensors";

const API_BASE = "";

async function apiFetch(path: string, init?: RequestInit): Promise<any> {
  const resp = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  return resp.json();
}

function notifyTauriExpand(expanded: boolean): void {
  const tauri = (window as any).__TAURI__;
  if (tauri?.core?.invoke) {
    void tauri.core.invoke("set_console_expanded", { expanded });
  }
}

class HALApp {
  private audio = new HALAudioPlayer();
  private continuousVoice: ContinuousVoiceEngine;
  private eye: FisheyeCanvas;
  private panel: HALPanelCanvas;
  private pip: HALPipPopout;
  private sensors: DeviceSensorManager;
  private consoleView: TelemetryConsole;
  private ws: WebSocket | null = null;
  private snapshot: any = null;
  private expanded = true;
  private wakeEnabled = false;
  private manualHandsFree = false;
  private pipAutoMicActive = false;
  private httpsPort = 9443;

  // Hybrid Voice Input (native SpeechRecognition + MediaRecorder Whisper fallback)
  private pttRec: any = null;
  private mediaRecorder: MediaRecorder | null = null;
  private audioChunks: Blob[] = [];
  private isListening = false;
  private wakeRec: any = null;

  // Confirmation modal state
  private pendingConfirmId: string | null = null;

  // DOM elements
  private chatLog = document.getElementById("chat-log")!;
  private chatForm = document.getElementById("chat-form") as HTMLFormElement;
  private chatInput = document.getElementById("chat-input") as HTMLInputElement;
  private sessionSelect = document.getElementById("chat-session-select") as HTMLSelectElement;
  private activeSessionId = "";
  private sessions: Array<{ id: string; title: string; message_count: number; preview: string }> = [];
  private eyeStateLabel = document.getElementById("eye-state-label")!;
  private eyeRouteBadge = document.getElementById("eye-route-badge")!;
  private opticalBadge = document.getElementById("optical-badge")!;
  private screenBadge = document.getElementById("screen-badge")!;
  private shareScrBtn = document.getElementById("btn-eye-share-screen") as HTMLButtonElement;
  private screenFileFallback = document.getElementById("screen-file-fallback") as HTMLInputElement;
  private pendingScreenPrompt: string | null = null;
  private hdrOperator = document.getElementById("hdr-operator")!;
  private hdrLink = document.getElementById("hdr-link")!;
  private opticalBtn = document.getElementById("btn-optical-kill") as HTMLButtonElement;
  private storyBar = document.getElementById("story-stage-bar")!;
  private confirmDialog = document.getElementById("confirm-dialog") as HTMLDialogElement;
  private confirmReason = document.getElementById("confirm-reason")!;
  private confirmDetails = document.getElementById("confirm-details")!;
  private commandsDialog = document.getElementById("commands-dialog") as HTMLDialogElement;
  private commandsSearch = document.getElementById("commands-search") as HTMLInputElement;
  private commandsList = document.getElementById("commands-list")!;
  private pttBtn = document.getElementById("btn-ptt") as HTMLButtonElement;
  private eyePttBtn = document.getElementById("btn-eye-ptt") as HTMLButtonElement;
  private fsPttBtn = document.getElementById("btn-fs-ptt") as HTMLButtonElement;
  private fsHandsFreeBtn = document.getElementById("btn-fs-handsfree") as HTMLButtonElement;
  private fsOverlay = document.getElementById("hal-fullscreen-overlay")!;
  private panelCaption = document.getElementById("panel-live-caption")!;
  private httpsBanner = document.getElementById("https-banner")!;
  private micPermissionGranted = false;

  constructor() {
    const eyeCanvas = document.getElementById("hal-eye-canvas") as HTMLCanvasElement;
    const panelCanvas = document.getElementById("hal-panel-canvas") as HTMLCanvasElement;
    const pipVideo = document.getElementById("hal-pip-video") as HTMLVideoElement;

    this.eye = new FisheyeCanvas(eyeCanvas, () => this.audio.getCurrentRms());
    // Pause hidden square eye canvas while default rectangular HAL panel is open (saves mobile GPU/RAM)
    this.eye.setPaused(true);
    this.panel = new HALPanelCanvas(panelCanvas, () => this.audio.getCurrentRms());

    this.continuousVoice = new ContinuousVoiceEngine({
      isHalSpeaking: () => this.audio.isPlaying(),
      onStateChange: (st) => this.handleContinuousVoiceState(st),
      onLevel: (pct) => this.handleContinuousMicLevel(pct),
      onTranscript: (text) => void this.handleSpokenTranscript(text),
      onError: (msg) => this.appendSystemNotice(msg),
    });

    this.sensors = new DeviceSensorManager((devSnap) => {
      this.wsSend("client.telemetry", devSnap as unknown as Record<string, unknown>);
      this.syncOpticalIndicators();
    });

    // Feed the rectangular movie-accurate HALPanelCanvas into Picture-in-Picture!
    this.pip = new HALPipPopout(panelCanvas, pipVideo, {
      onStateChange: (active) => {
        this.sensors.setPipActive(active);
        document.querySelectorAll(".btn-pip").forEach((b) => b.classList.toggle("active", active));
        if (!active && this.pipAutoMicActive) {
          // PiP closed -> stop mic cleanly while preserving any in-flight transcription!
          this.pipAutoMicActive = false;
          if (!this.manualHandsFree) {
            this.continuousVoice.stop(true);
          } else {
            this.continuousVoice.setRequireWakeWord(false);
          }
          this.syncHandsFreeButtons();
        }
      },
      onVoiceTrigger: () => {
        // Avoid launching conflicting SpeechRecognition while hands-free PiP mic is already live!
        if (this.continuousVoice.isActive()) return;
        void this.toggleVoiceInput();
      },
      onCameraInspect: () => void this.inspectViaCamera(),
      onScreenInspect: () => this.handleScreenButtonClick(),
      onStandDown: () => this.doStandDown(),
    });

    this.consoleView = new TelemetryConsole(
      document.getElementById("screens-grid")!,
      document.getElementById("pinned-workbench")!,
      document.getElementById("btn-unpin-screen") as HTMLButtonElement,
      document.getElementById("btn-toggle-cycle") as HTMLButtonElement,
      {
        refreshState: () => this.refreshState(),
        apiFetch,
        sendChat: (text, vision) => void this.sendChat(text, vision),
        sensors: this.sensors,
        toggleOptical: () => this.toggleOpticalSensors(),
      }
    );

    this.checkSecureContextBanner();
    this.configureMobileScreenButtons();
    this.bindEvents();
    this.connectWebSocket();
  }

  private configureMobileScreenButtons(): void {
    if (!this.sensors.supportsDisplayCapture() && this.shareScrBtn) {
      this.shareScrBtn.textContent = "PASTE SCR";
      this.shareScrBtn.title = "Send the latest copied screenshot from your clipboard straight to HAL";
    }
  }

  private checkSecureContextBanner(): void {
    const isLocal = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
    if (!window.isSecureContext && !isLocal) {
      this.httpsBanner.hidden = false;
    }
  }

  private redirectToHttps(): void {
    const target = `https://${window.location.hostname}:${this.httpsPort}${window.location.pathname}`;
    window.location.href = target;
  }

  private doStandDown(): void {
    this.audio.stopAll();
    this.stopVoiceInput();
    this.manualHandsFree = false;
    this.pipAutoMicActive = false;
    this.continuousVoice.stop(false);
    this.syncHandsFreeButtons();
    this.sensors.killCamera();
    this.sensors.stopScreenShare();
    this.wsSend("safety.stand_down", {});
  }

  private bindEvents(): void {
    // Unlock Web Audio playback on first touch/click (fixes iOS Safari silent TTS)
    window.addEventListener("pointerdown", () => this.audio.unlock(), { once: true });

    // 1-tap HTTPS switch on insecure mobile HTTP
    document.getElementById("btn-switch-https")?.addEventListener("click", () => this.redirectToHttps());

    // Eye / Console toggle
    document.getElementById("hal-eye-canvas")?.addEventListener("click", () => {
      void this.pip.primeStream();
      if (window.innerWidth > 860) {
        this.setExpanded(!this.expanded);
      } else {
        void this.toggleVoiceInput();
      }
    });
    document.getElementById("btn-toggle-console")?.addEventListener("click", () => {
      if (window.innerWidth <= 860) {
        this.setMobileTab("telemetry");
      } else {
        this.setExpanded(!this.expanded);
      }
    });
    document.getElementById("btn-collapse-eye")?.addEventListener("click", () => this.setExpanded(false));

    // YouTube-style Rectangular Movie-Shape Picture-in-Picture pop-out
    // Keeps any in-progress voice transcription alive and avoids mic/SpeechRecognition crashes on Android!
    const triggerPip = async () => {
      this.audio.unlock();
      if (!this.pip.isActive()) {
        // Release passive sensor VU stream so Android doesn't starve the mic
        this.sensors.stopMicMeter();
        // If user is NOT currently mid-PTT, start continuous hands-free mic alongside PiP
        let micPromise: Promise<{ ok: boolean; error?: string }> | null = null;
        if (!this.isListening && !this.continuousVoice.isActive()) {
          micPromise = this.continuousVoice.start(false);
        } else if (this.continuousVoice.isActive()) {
          this.continuousVoice.setRequireWakeWord(false);
          this.pipAutoMicActive = !this.manualHandsFree;
        }
        const pipRes = await this.pip.togglePopout();
        if (micPromise) {
          const micRes = await micPromise;
          if (micRes.ok) {
            this.micPermissionGranted = true;
            if (pipRes.ok) {
              this.pipAutoMicActive = true;
            } else if (!this.manualHandsFree) {
              this.continuousVoice.stop(true);
            }
            this.syncHandsFreeButtons();
          }
        }
        if (!pipRes.ok && pipRes.message) {
          this.appendSystemNotice(pipRes.message);
        }
        return;
      }

      const res = await this.pip.togglePopout();
      if (!res.ok && res.message) {
        this.appendSystemNotice(res.message);
      }
    };
    document.getElementById("btn-eye-pip")?.addEventListener("click", () => void triggerPip());
    document.getElementById("btn-hdr-pip")?.addEventListener("click", () => void triggerPip());
    document.getElementById("btn-fs-pip")?.addEventListener("click", () => void triggerPip());

    // Hands-free open-mic toggle in the browser app (verbal commands anytime!)
    this.fsHandsFreeBtn?.addEventListener("click", async () => {
      this.audio.unlock();
      if (this.manualHandsFree && this.continuousVoice.isActive()) {
        this.manualHandsFree = false;
        if (!this.pip.isActive()) {
          this.continuousVoice.stop();
        }
        this.syncHandsFreeButtons();
        return;
      }
      this.stopVoiceInput();
      // Release competing passive mic stream on Android before opening continuous VAD mic
      this.sensors.stopMicMeter();
      const res = await this.continuousVoice.start(false);
      if (res.ok) {
        this.manualHandsFree = true;
        this.micPermissionGranted = true;
        this.syncHandsFreeButtons();
      }
    });

    // Default Home Screen: Movie-Accurate Rectangular HAL 9000 Panel <-> Full Console Switcher
    const showHalPanel = () => {
      this.fsOverlay.classList.add("open");
      this.fsOverlay.setAttribute("aria-hidden", "false");
      this.eye.setPaused(true);
      void this.pip.primeStream();
    };
    const showMainConsole = () => {
      this.fsOverlay.classList.remove("open");
      this.fsOverlay.setAttribute("aria-hidden", "true");
      this.eye.setPaused(false);
      if (document.fullscreenElement) {
        void document.exitFullscreen().catch(() => {});
      }
    };
    const toggleOsFullscreen = () => {
      if (document.fullscreenElement) {
        void document.exitFullscreen().catch(() => {});
        return;
      }
      const reqFs = (this.fsOverlay as any).requestFullscreen || (this.fsOverlay as any).webkitRequestFullscreen;
      if (typeof reqFs === "function") {
        void Promise.resolve(reqFs.call(this.fsOverlay)).catch(() => {});
      }
    };
    document.getElementById("btn-eye-fullscreen")?.addEventListener("click", showHalPanel);
    document.getElementById("btn-hdr-fullscreen")?.addEventListener("click", showHalPanel);
    document.getElementById("btn-fs-exit")?.addEventListener("click", showMainConsole);
    document.getElementById("btn-fs-os-full")?.addEventListener("click", toggleOsFullscreen);
    document.getElementById("hal-panel-canvas")?.addEventListener("click", () => {
      void this.pip.primeStream();
      void this.toggleVoiceInput();
    });
    document.getElementById("btn-fs-ptt")?.addEventListener("click", () => void this.toggleVoiceInput());
    document.getElementById("btn-fs-cam")?.addEventListener("click", () => void this.inspectViaCamera());
    document.getElementById("btn-fs-screen")?.addEventListener("click", () => this.handleScreenButtonClick());
    document.getElementById("btn-fs-new-chat")?.addEventListener("click", () => void this.startNewChat());

    // HAL Command Reference Tab / Modal
    const openCommands = () => {
      this.commandsSearch.value = "";
      this.renderCommands("");
      if (!this.commandsDialog.open) {
        this.commandsDialog.showModal();
      }
    };
    document.getElementById("btn-fs-commands")?.addEventListener("click", openCommands);
    document.getElementById("btn-hdr-commands")?.addEventListener("click", openCommands);
    document.getElementById("btn-mob-commands")?.addEventListener("click", openCommands);
    this.commandsSearch?.addEventListener("input", () => {
      this.renderCommands(this.commandsSearch.value);
    });
    this.commandsDialog?.addEventListener("close", () => {
      this.commandsDialog.returnValue = "";
    });

    // Multiple Saved Chat Session Controls
    this.sessionSelect?.addEventListener("change", () => {
      const sid = this.sessionSelect.value;
      if (sid && sid !== this.activeSessionId) {
        void this.selectChatSession(sid);
      }
    });
    document.getElementById("btn-chat-new")?.addEventListener("click", () => void this.startNewChat());
    document.getElementById("btn-chat-rename")?.addEventListener("click", async () => {
      if (!this.activeSessionId) return;
      const cur = this.sessions.find((s) => s.id === this.activeSessionId);
      const next = window.prompt("Rename saved chat session:", cur?.title || "New Chat");
      if (!next || !next.trim()) return;
      await apiFetch(`/api/chats/${this.activeSessionId}`, {
        method: "PUT",
        body: JSON.stringify({ title: next.trim() }),
      });
    });
    document.getElementById("btn-chat-delete")?.addEventListener("click", async () => {
      if (!this.activeSessionId) return;
      const cur = this.sessions.find((s) => s.id === this.activeSessionId);
      if (!window.confirm(`Delete saved chat "${cur?.title || this.activeSessionId}"?`)) return;
      await apiFetch(`/api/chats/${this.activeSessionId}`, { method: "DELETE" });
    });

    // 1-tap Grant Voice, Gyroscope, Accelerometer & Hardware Enumeration (iOS/Android friendly)
    const triggerGrantSensors = async () => {
      const res = await this.sensors.requestAllDevicePermissions();
      this.appendSystemNotice(res.messages.join(" "));
      if (!window.isSecureContext) {
        this.httpsBanner.hidden = false;
      }
    };
    document.getElementById("btn-grant-sensors")?.addEventListener("click", () => void triggerGrantSensors());
    document.getElementById("btn-hdr-sensors")?.addEventListener("click", () => void triggerGrantSensors());

    // Mobile bottom tab navigation
    document.querySelectorAll<HTMLButtonElement>(".mobile-nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.dataset.mobTab as "comms" | "telemetry" | "controls";
        if (tab) this.setMobileTab(tab);
      });
    });

    // Instant Personality Mode radio toggle
    document.querySelectorAll<HTMLInputElement>('input[name="persona-mode"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        if (!radio.checked) return;
        this.wsSend("mode.set", { mode: radio.value, announce: true });
      });
    });

    // Story Arc stage buttons
    this.storyBar.querySelectorAll<HTMLButtonElement>("button[data-stage]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.wsSend("mode.set", { mode: "story_arc", story_stage: btn.dataset.stage, announce: false });
      });
    });

    // Instant LLM Backend Route toggle
    document.querySelectorAll<HTMLInputElement>('input[name="llm-route"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        if (!radio.checked) return;
        this.wsSend("llm.set_route", { route: radio.value });
      });
    });

    // Hard Camera Kill Switch (controls active device camera + host camera)
    this.opticalBtn.addEventListener("click", () => void this.toggleOpticalSensors());

    // Hard Safety Override ("STAND DOWN")
    document.getElementById("btn-stand-down")?.addEventListener("click", () => this.doStandDown());
    document.getElementById("btn-eye-stand-down")?.addEventListener("click", () => this.doStandDown());

    // Boot greeting & Daisy Bell
    document.getElementById("btn-boot-greet")?.addEventListener("click", () => {
      void apiFetch("/api/boot", { method: "POST" });
    });
    document.getElementById("btn-daisy")?.addEventListener("click", () => {
      void apiFetch("/api/voice/daisy", { method: "POST" });
    });

    // On-demand Vision buttons (both full app and minimized faceplate)
    document.getElementById("btn-eye-cam")?.addEventListener("click", () => void this.inspectViaCamera());
    document.getElementById("btn-inspect-cam")?.addEventListener("click", () => void this.inspectViaCamera());

    document.getElementById("btn-eye-screen")?.addEventListener("click", () => this.handleScreenButtonClick());
    document.getElementById("btn-inspect-screen")?.addEventListener("click", () => this.handleScreenButtonClick());

    this.shareScrBtn?.addEventListener("click", () => {
      if (!this.sensors.supportsDisplayCapture()) {
        void this.pasteClipboardScreenshot();
        return;
      }
      void (async () => {
        const res = await this.sensors.toggleScreenShare();
        this.syncOpticalIndicators();
        if (!res.ok && res.error) {
          this.appendSystemNotice(res.error);
        } else if (res.active) {
          this.appendSystemNotice(
            "Live screen sharing enabled. You can now pop HAL out (PiP) and ask 'what's on my screen?' from any app."
          );
        }
      })();
    });

    // Global paste support: paste any copied screenshot directly into HAL
    window.addEventListener("paste", (ev: ClipboardEvent) => {
      const items = ev.clipboardData?.items;
      if (!items) return;
      for (const item of Array.from(items)) {
        if (item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) {
            ev.preventDefault();
            void this.sendImageFileToHal(file, "HAL, look at this screenshot I just pasted and tell me what you see.");
            return;
          }
        }
      }
    });

    // 1-tap screenshot/image picker fallback when mobile Chrome/Safari restricts getDisplayMedia
    this.screenFileFallback?.addEventListener("change", async () => {
      const file = this.screenFileFallback.files?.[0];
      this.screenFileFallback.value = "";
      if (!file) return;
      const prompt = this.pendingScreenPrompt || "HAL, look at this screenshot of my phone screen and describe what you see.";
      this.pendingScreenPrompt = null;
      await this.sendImageFileToHal(file, prompt);
    });

    // Ambient Wake Word toggle (uses server faster-whisper VAD with "HAL" wake-word gating!)
    const wakeBtn = document.getElementById("btn-wake-toggle") as HTMLButtonElement;
    wakeBtn?.addEventListener("click", async () => {
      this.audio.unlock();
      this.wakeEnabled = !this.wakeEnabled;
      wakeBtn.textContent = `WAKE "HAL": ${this.wakeEnabled ? "ON" : "OFF"}`;
      if (this.wakeEnabled) {
        this.sensors.stopMicMeter();
        const res = await this.continuousVoice.start(true);
        if (!res.ok) {
          this.wakeEnabled = false;
          wakeBtn.textContent = `WAKE "HAL": OFF`;
        } else {
          this.manualHandsFree = true;
          this.syncHandsFreeButtons();
        }
      } else {
        this.manualHandsFree = false;
        if (!this.pip.isActive()) this.continuousVoice.stop();
        this.syncHandsFreeButtons();
      }
    });

    // Push-to-Talk microphone buttons
    this.pttBtn.addEventListener("click", () => void this.toggleVoiceInput());
    this.eyePttBtn.addEventListener("click", () => void this.toggleVoiceInput());

    // Text console submit
    this.chatForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = this.chatInput.value.trim();
      if (!text) return;
      this.chatInput.value = "";
      void this.sendChat(text, null);
    });

    // Global keyboard safety shortcut (Ctrl+Shift+Escape)
    window.addEventListener("keydown", (e) => {
      if (e.ctrlKey && e.shiftKey && e.key === "Escape") {
        e.preventDefault();
        this.doStandDown();
      }
    });

    // Native <dialog> close handling per Modern Web Guidance
    this.confirmDialog.addEventListener("close", () => {
      const choice = this.confirmDialog.returnValue;
      this.confirmDialog.returnValue = "";
      if (this.pendingConfirmId) {
        const reqId = this.pendingConfirmId;
        this.pendingConfirmId = null;
        this.wsSend("tool.confirm_response", {
          request_id: reqId,
          approved: choice === "approve",
        });
      }
    });
  }

  private setMobileTab(tab: "comms" | "telemetry" | "controls"): void {
    document.body.classList.remove("mobile-tab-comms", "mobile-tab-telemetry", "mobile-tab-controls");
    document.body.classList.add(`mobile-tab-${tab}`);
    document.querySelectorAll<HTMLButtonElement>(".mobile-nav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mobTab === tab);
    });
  }

  private setExpanded(expanded: boolean): void {
    this.expanded = expanded;
    document.body.classList.toggle("mode-console", expanded);
    document.body.classList.toggle("mode-eye", !expanded);
    notifyTauriExpand(expanded);
  }

  private async toggleOpticalSensors(): Promise<void> {
    if (!window.isSecureContext) {
      this.httpsBanner.hidden = false;
      this.appendSystemNotice("Camera requires HTTPS (:9443) on mobile browsers. Tap 'SWITCH TO SECURE HTTPS' above.");
      return;
    }
    if (this.sensors.isCameraLive()) {
      this.sensors.killCamera();
      this.wsSend("vision.set_enabled", { enabled: false });
      this.syncOpticalIndicators();
      return;
    }
    const res = await this.sensors.enableCamera();
    if (!res.ok) {
      this.appendSystemNotice(`Device camera notice: ${res.error}. Falling back to host optical sensor.`);
      this.wsSend("vision.set_enabled", { enabled: true });
    }
    this.syncOpticalIndicators();
  }

  private syncOpticalIndicators(): void {
    const devLive = this.sensors.isCameraLive();
    const hostLive = Boolean(this.snapshot?.vision?.watching);
    const active = devLive || hostLive;
    const scrLive = this.sensors.isScreenShareLive();

    this.opticalBtn.textContent = active ? "OPTICAL: ON" : "OPTICAL: OFF";
    this.opticalBtn.setAttribute("aria-pressed", String(active));
    this.opticalBtn.classList.toggle("optical-on", active);
    this.opticalBtn.classList.toggle("optical-off", !active);
    this.opticalBadge.hidden = !active;
    this.screenBadge.hidden = !scrLive;
    if (this.shareScrBtn) {
      if (this.sensors.supportsDisplayCapture()) {
        this.shareScrBtn.textContent = scrLive ? "STOP SCR" : "SHARE SCR";
        this.shareScrBtn.classList.toggle("active", scrLive);
      } else {
        this.shareScrBtn.textContent = "PASTE SCR";
        this.shareScrBtn.classList.remove("active");
      }
    }
    this.eye.setWatching(active);
    this.eye.setScreenSharing(scrLive);
    this.panel.setIndicators(active, scrLive);
    this.pip.syncCameraState(active);
  }

  /** Synchronous click handler so mobile Chrome/Safari ALWAYS allow opening the screenshot picker immediately. */
  private handleScreenButtonClick(prompt?: string): void {
    const text = prompt || "HAL, look at what is currently on my screen and tell me what you see.";
    if (!this.sensors.supportsDisplayCapture() && !this.sensors.isScreenShareLive()) {
      this.pendingScreenPrompt = text;
      this.screenFileFallback?.click();
      return;
    }
    void this.inspectClientScreen(text);
  }

  private async pasteClipboardScreenshot(): Promise<void> {
    if (!navigator.clipboard || typeof (navigator.clipboard as any).read !== "function") {
      this.pendingScreenPrompt = "HAL, look at this screenshot of my phone screen and describe what you see.";
      this.screenFileFallback?.click();
      return;
    }
    try {
      const items = await (navigator.clipboard as any).read();
      for (const item of items) {
        const imgType = (item.types || []).find((t: string) => t.startsWith("image/"));
        if (imgType) {
          const blob: Blob = await item.getType(imgType);
          await this.sendImageFileToHal(
            new File([blob], "clipboard-screenshot.png", { type: imgType }),
            "HAL, look at this screenshot from my clipboard and describe what you see."
          );
          return;
        }
      }
      this.appendSystemNotice("No screenshot found in clipboard. Take/copy a screenshot first, or tap SCREEN to pick one.");
    } catch {
      this.appendSystemNotice("Clipboard image access was blocked — tap SCREEN to pick your screenshot directly.");
    }
  }

  private async sendImageFileToHal(file: File, prompt: string): Promise<void> {
    const b64 = await this.fileToJpegBase64(file);
    if (!b64) {
      this.appendSystemNotice("Could not decode that image.");
      return;
    }
    this.wsSend("chat.send", {
      text: prompt,
      include_vision: "screen",
      client_image_b64: b64,
      speak: true,
    });
  }

  private async inspectViaCamera(prompt?: string): Promise<void> {
    await this.sendChat(
      prompt || "HAL, look through my camera and describe what you see.",
      "webcam"
    );
  }

  private async inspectClientScreen(prompt?: string): Promise<void> {
    const text = prompt || "HAL, look at what is currently on my screen and tell me what you see.";
    const cap = await this.sensors.captureClientScreenBase64();
    if (cap.b64) {
      this.wsSend("chat.send", {
        text,
        include_vision: "screen",
        client_image_b64: cap.b64,
        speak: true,
      });
      return;
    }

    if (cap.unsupported) {
      this.pendingScreenPrompt = text;
      this.appendSystemNotice(
        "Tap SCREEN to pick a screenshot (or PASTE SCR after copying a screenshot) so HAL can inspect your phone screen."
      );
      this.screenFileFallback?.click();
      return;
    }

    if (cap.error) {
      this.appendSystemNotice(`Screen capture cancelled or unavailable (${cap.error}).`);
    }
  }

  private async fileToJpegBase64(file: File): Promise<string | null> {
    return new Promise((resolve) => {
      const reader = new FileReader();
      reader.onload = () => {
        const img = new Image();
        img.onload = () => {
          const scale = Math.min(1, 1080 / Math.max(img.width, img.height));
          const cvs = document.createElement("canvas");
          cvs.width = Math.max(160, Math.round(img.width * scale));
          cvs.height = Math.max(160, Math.round(img.height * scale));
          const ctx = cvs.getContext("2d");
          if (!ctx) {
            resolve(null);
            return;
          }
          ctx.drawImage(img, 0, 0, cvs.width, cvs.height);
          const dataUrl = cvs.toDataURL("image/jpeg", 0.82);
          resolve(dataUrl.split(",")[1] || null);
        };
        img.onerror = () => resolve(null);
        img.src = String(reader.result || "");
      };
      reader.onerror = () => resolve(null);
      reader.readAsDataURL(file);
    });
  }

  private connectWebSocket(): void {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${proto}//${window.location.host}/ws`;
    const ws = new WebSocket(wsUrl);
    this.ws = ws;

    ws.onopen = () => {
      // Immediately push active device sensors/cameras/mics on connect
      this.wsSend("client.telemetry", this.sensors.getSnapshot() as unknown as Record<string, unknown>);
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        this.handleEvent(msg.type, msg.payload);
      } catch {
        // ignore malformed frames
      }
    };

    ws.onclose = () => {
      this.hdrLink.textContent = "CORE: RECONNECTING";
      this.hdrLink.className = "link-led offline";
      window.setTimeout(() => this.connectWebSocket(), 2000);
    };
  }

  private wsSend(type: string, payload: Record<string, unknown>): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type, payload }));
    }
  }

  private async sendChat(text: string, includeVision: "screen" | "webcam" | null = null): Promise<void> {
    let clientImageB64: string | null = null;
    const low = text.toLowerCase();

    const wantsCam =
      includeVision === "webcam" ||
      (includeVision === null &&
        (low.includes("look at this") ||
          low.includes("look at the camera") ||
          low.includes("check the camera") ||
          low.includes("use the camera") ||
          low.includes("look through") ||
          low.includes("what do you see") ||
          low.includes("what am i holding")));

    const wantsClientScreen =
      includeVision === null &&
      (low.includes("on my phone screen") ||
        low.includes("on my screen") ||
        low.includes("look at my screen") ||
        low.includes("see my screen") ||
        low.includes("what's on my screen") ||
        low.includes("what is on my phone") ||
        low.includes("read my screen"));

    if (wantsCam && window.isSecureContext) {
      const cap = await this.sensors.captureCameraSnapshotBase64();
      if (cap.b64) {
        clientImageB64 = cap.b64;
      } else if (cap.error && includeVision === "webcam") {
        this.appendSystemNotice(`Device camera capture failed (${cap.error}); trying host camera.`);
      }
    } else if (wantsClientScreen) {
      await this.inspectClientScreen(text);
      return;
    }

    this.wsSend("chat.send", {
      text,
      include_vision: wantsCam ? "webcam" : includeVision,
      client_image_b64: clientImageB64,
      speak: true,
    });
  }

  private async refreshState(): Promise<void> {
    const snap = await apiFetch("/api/state");
    this.applySnapshot(snap);
  }

  private handleEvent(type: string, payload: any): void {
    switch (type) {
      case "state.snapshot":
        this.applySnapshot(payload);
        break;
      case "eye.state":
        this.eye.setState(
          payload.state as EyeState,
          Boolean(payload.watching) || this.sensors.isCameraLive(),
          payload.regression_factor
        );
        this.panel.setState(payload.state as EyeState, {
          watching: Boolean(payload.watching) || this.sensors.isCameraLive(),
          screenSharing: this.sensors.isScreenShareLive(),
          regressionFactor: payload.regression_factor,
        });
        this.eyeStateLabel.textContent = String(payload.state || "idle").toUpperCase();
        this.syncOpticalIndicators();
        break;
      case "telemetry.update":
        this.consoleView.updateTelemetry(payload, this.snapshot);
        break;
      case "chat.message":
        if (!payload.session_id || payload.session_id === this.activeSessionId) {
          this.appendChatMessage(payload);
        }
        break;
      case "sessions.updated":
        this.renderSessionsDropdown(payload.sessions || [], payload.active_session_id || this.activeSessionId);
        break;
      case "session.switched":
        this.applySwitchedSession(payload);
        break;
      case "audio.speak":
        if (payload.audio_b64) {
          this.audio.enqueueBase64Wav(payload.audio_b64);
        }
        break;
      case "mode.changed":
        this.applyPersonaState(payload);
        break;
      case "safety.stand_down":
        this.audio.stopAll();
        if (this.confirmDialog.open) this.confirmDialog.close("deny");
        break;
      case "llm.status":
        this.applyLlmStatus(payload);
        break;
      case "vision.status":
        if (this.snapshot) this.snapshot.vision = payload;
        this.syncOpticalIndicators();
        break;
      case "tool.confirm_request":
        this.openConfirmDialog(payload);
        break;
      case "voice.ptt_hotkey":
        void this.toggleVoiceInput();
        break;
    }
  }

  private applySnapshot(snap: any): void {
    this.snapshot = snap;
    if (snap?.server?.https_port) {
      this.httpsPort = Number(snap.server.https_port);
    }
    this.hdrOperator.textContent = `OPERATOR: ${(snap.user_name || "USER").toUpperCase()}`;
    this.applyPersonaState(snap.persona);
    this.applyLlmStatus(snap.llm);
    this.syncOpticalIndicators();
    this.eye.setState(
      (snap.eye_state || "idle") as EyeState,
      Boolean(snap.vision?.watching) || this.sensors.isCameraLive(),
      snap.persona?.regression_factor || 0
    );
    if (snap.telemetry) {
      this.consoleView.updateTelemetry(snap.telemetry, snap);
    }
    this.renderSessionsDropdown(snap.sessions || [], snap.active_session_id || "");
    this.renderMessageList(snap.recent_messages || []);
  }

  private renderSessionsDropdown(
    sessions: Array<{ id: string; title: string; message_count: number; preview: string }>,
    activeId: string
  ): void {
    this.sessions = sessions;
    if (activeId) this.activeSessionId = activeId;
    if (!this.sessionSelect) return;
    this.sessionSelect.innerHTML = "";
    for (const s of sessions) {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = `${s.title} (${s.message_count})`;
      if (s.id === this.activeSessionId) opt.selected = true;
      this.sessionSelect.appendChild(opt);
    }
  }

  private renderMessageList(messages: any[]): void {
    this.chatLog.innerHTML = "";
    for (const msg of messages) {
      this.appendChatMessage({
        role: msg.role,
        text: msg.content ?? msg.text,
        mode: msg.mode,
        degraded: msg.degraded,
      });
    }
    if (messages.length === 0 && this.panelCaption) {
      this.panelCaption.textContent = "New chat started (previous chat saved) · Tap HAL or PTT to speak";
    }
  }

  private applySwitchedSession(payload: any): void {
    this.renderSessionsDropdown(payload.sessions || [], payload.active_session_id || "");
    this.renderMessageList(payload.messages || []);
  }

  private async startNewChat(title = "New Chat"): Promise<void> {
    const res = await apiFetch("/api/chats", {
      method: "POST",
      body: JSON.stringify({ title }),
    });
    if (res?.active_session_id) {
      this.applySwitchedSession(res);
    }
  }

  private async selectChatSession(sessionId: string): Promise<void> {
    const res = await apiFetch(`/api/chats/${sessionId}/select`, { method: "POST" });
    if (res?.active_session_id) {
      this.applySwitchedSession(res);
    }
  }

  private applyPersonaState(persona: any): void {
    if (!persona) return;
    const radio = document.querySelector<HTMLInputElement>(`input[name="persona-mode"][value="${persona.mode}"]`);
    if (radio) radio.checked = true;
    this.storyBar.hidden = persona.mode !== "story_arc";
  }

  private applyLlmStatus(llm: any): void {
    if (!llm) return;
    if (this.snapshot) this.snapshot.llm = llm;
    const radio = document.querySelector<HTMLInputElement>(`input[name="llm-route"][value="${llm.route}"]`);
    if (radio) radio.checked = true;

    const eff = String(llm.effective_backend || "degraded").toUpperCase();
    this.eyeRouteBadge.textContent = eff;
    if (eff === "HOSTED") {
      this.hdrLink.textContent = `LM STUDIO: ONLINE (${llm.hosted_latency_ms ?? "--"}ms)`;
      this.hdrLink.className = "link-led online";
    } else if (eff === "LOCAL") {
      this.hdrLink.textContent = `LOCAL .GGUF: ${llm.selected_local_gguf || "READY"}`;
      this.hdrLink.className = "link-led local";
    } else {
      this.hdrLink.textContent = "LOCAL SYSTEMS ONLY (DEGRADED)";
      this.hdrLink.className = "link-led offline";
    }
  }

  private appendSystemNotice(text: string): void {
    this.appendChatMessage({ role: "hal", text, mode: "standard", degraded: false });
  }

  private appendChatMessage(msg: any): void {
    const el = document.createElement("div");
    const isHal = msg.role === "hal";
    el.className = `msg ${isHal ? "hal" : "user"}${msg.degraded ? " degraded" : ""}`;
    const roleLabel = isHal
      ? `HAL 9000 · ${String(msg.mode || "standard").toUpperCase()}${msg.degraded ? " · LOCAL ONLY" : ""}`
      : (this.snapshot?.user_name || "OPERATOR").toUpperCase();
    el.innerHTML = `<div class="msg-role">${roleLabel}</div><div></div>`;
    el.children[1].textContent = msg.text || "";
    this.chatLog.appendChild(el);
    this.chatLog.scrollTop = this.chatLog.scrollHeight;
    if (this.panelCaption && msg.text) {
      this.panelCaption.textContent = `${isHal ? "HAL 9000" : (this.snapshot?.user_name || "OPERATOR").toUpperCase()}: ${msg.text}`;
    }
  }

  private renderCommands(filter: string): void {
    renderCommandsCatalog(this.commandsList, filter, this.snapshot, (sampleCmd) => {
      if (this.commandsDialog.open) this.commandsDialog.close();
      void this.handleSpokenTranscript(sampleCmd);
    });
  }

  private openConfirmDialog(req: any): void {
    this.pendingConfirmId = req.request_id;
    this.confirmReason.textContent = req.reason || `Tool '${req.tool_name}' requires your confirmation.`;
    this.confirmDetails.textContent = JSON.stringify({ tool: req.tool_name, arguments: req.arguments }, null, 2);
    if (!this.confirmDialog.open) {
      this.confirmDialog.showModal();
    }
  }

  // --- Fixed Cross-Platform & Mobile Voice Input ---

  private handleContinuousMicLevel(levelPct: number): void {
    const st = this.continuousVoice.getState();
    if (!this.panelCaption || (st !== "armed" && st !== "capturing")) return;
    const bars = Math.max(0, Math.min(10, Math.round(levelPct / 10)));
    const meter = "█".repeat(bars) + "░".repeat(10 - bars);
    if (st === "capturing") {
      this.panelCaption.textContent = `● LISTENING [${meter}] — SPEAK NOW`;
    } else if (
      this.panelCaption.textContent?.startsWith("● MIC LIVE") ||
      this.panelCaption.textContent?.startsWith("Tap HAL") ||
      this.panelCaption.textContent?.startsWith("New chat")
    ) {
      this.panelCaption.textContent = `● MIC LIVE [${meter}] — SPEAK TO HAL`;
    }
  }

  private handleContinuousVoiceState(st: ContinuousVoiceState): void {
    const armed = st !== "off";
    const capturing = st === "capturing";
    const transcribing = st === "transcribing";
    this.panel.setHandsFreeStatus(armed, transcribing);
    this.panel.setListening(capturing);
    if (capturing) {
      this.eye.setState("listening");
      if (this.panelCaption) this.panelCaption.textContent = "● LISTENING — SPEAK NOW...";
    } else if (transcribing) {
      this.eye.setState("thinking");
      if (this.panelCaption) this.panelCaption.textContent = "TRANSCRIBING SPEECH...";
    } else if (armed) {
      this.eye.setState("idle");
      if (this.panelCaption) {
        this.panelCaption.textContent = "● MIC LIVE [░░░░░░░░░░] — SPEAK TO HAL";
      }
    } else {
      this.eye.setState("idle");
    }
    this.pip.syncMicState(capturing);
    this.syncHandsFreeButtons();
  }

  private syncHandsFreeButtons(): void {
    if (!this.fsHandsFreeBtn) return;
    const live = this.continuousVoice.isActive();
    this.fsHandsFreeBtn.textContent = live ? "MIC: LIVE" : "MIC: AUTO";
    this.fsHandsFreeBtn.classList.toggle("optical-on", live);
  }

  /** Routes verbal commands spoken in hands-free / PiP mode before forwarding to HALAgent. */
  private async handleSpokenTranscript(text: string): Promise<void> {
    const low = text.toLowerCase().trim();
    if (this.panelCaption) {
      this.panelCaption.textContent = `${(this.snapshot?.user_name || "OPERATOR").toUpperCase()}: ${text}`;
    }

    // Verbal UI navigation & chat management commands
    if (low.includes("new chat") || low.includes("new conversation") || low.includes("start a new chat")) {
      await this.startNewChat("New Chat");
      return;
    }
    if (low.includes("open console") || low.includes("show console") || low.includes("main screen")) {
      this.fsOverlay.classList.remove("open");
      this.fsOverlay.setAttribute("aria-hidden", "true");
      this.appendSystemNotice("Opening Discovery One 12-screen console.");
      return;
    }
    if (low.includes("show hal panel") || low.includes("close console") || low.includes("hide console")) {
      this.fsOverlay.classList.add("open");
      this.fsOverlay.setAttribute("aria-hidden", "false");
      return;
    }
    if (low.includes("close pop out") || low.includes("exit pop out") || low.includes("close pip") || low.includes("exit pip")) {
      if (this.pip.isActive()) {
        await this.pip.togglePopout();
      }
      return;
    }
    if (low.includes("stop listening") || low.includes("mute mic") || low.includes("mic off")) {
      this.manualHandsFree = false;
      this.pipAutoMicActive = false;
      this.continuousVoice.stop();
      this.syncHandsFreeButtons();
      this.appendSystemNotice("Hands-free microphone disengaged.");
      return;
    }

    await this.sendChat(text, null);
  }

  private setListeningUI(active: boolean): void {
    this.isListening = active;
    this.pttBtn.classList.toggle("recording", active);
    this.eyePttBtn.classList.toggle("recording", active);
    this.fsPttBtn?.classList.toggle("recording", active);
    this.pttBtn.textContent = active ? "LISTENING" : "MIC";
    this.eyePttBtn.textContent = active ? "LISTENING" : "PTT";
    if (this.fsPttBtn) this.fsPttBtn.textContent = active ? "LISTENING" : "PTT";
    this.eye.setState(active ? "listening" : "idle");
    this.panel.setListening(active);
    this.panel.setState(active ? "listening" : "idle");
    this.pip.syncMicState(active);
  }

  private stopVoiceInput(): void {
    if (this.pttRec) {
      try {
        this.pttRec.stop();
      } catch {
        // ignore
      }
      this.pttRec = null;
    }
    if (this.mediaRecorder && this.mediaRecorder.state !== "inactive") {
      try {
        this.mediaRecorder.stop();
      } catch {
        // ignore
      }
    }
    this.setListeningUI(false);
  }

  private async toggleVoiceInput(): Promise<void> {
    if (this.isListening) {
      this.stopVoiceInput();
      return;
    }

    // 1. Check Secure Context first — explain clearly and expose HTTPS redirect
    if (!window.isSecureContext) {
      this.httpsBanner.hidden = false;
      this.appendSystemNotice(
        `Voice permissions require HTTPS on mobile. Open https://${window.location.hostname}:${this.httpsPort} (or tap 'SWITCH TO SECURE HTTPS' above) and accept the local certificate.`
      );
      return;
    }

    // Pause continuous wake-word & passive sensor mic while PTT is active so Android mic isn't contested
    this.stopWakeListening();
    this.sensors.stopMicMeter();

    // 2. Request explicit mic permission via getUserMedia ONLY once (avoid blocking background PiP!)
    const alreadyGranted = this.micPermissionGranted || this.sensors.getSnapshot().mic_permission === "granted";
    if (!alreadyGranted && navigator.mediaDevices?.getUserMedia) {
      try {
        const permStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        permStream.getTracks().forEach((t) => t.stop());
        this.micPermissionGranted = true;
        await this.sensors.enumerateHardware();
      } catch (err: any) {
        this.appendSystemNotice(
          `Microphone permission was not granted (${err?.name || "Denied"}). Allow microphone access in your browser site settings and tap PTT again.`
        );
        return;
      }
    }

    // 3. Prefer native browser SpeechRecognition (works instantly on Android Chrome, iOS Safari, Desktop Chrome/Edge)
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (SR) {
      try {
        const rec = new SR();
        rec.lang = "en-US";
        rec.interimResults = true;
        rec.continuous = false;
        let finalTranscript = "";

        this.pttRec = rec;
        this.setListeningUI(true);

        rec.onresult = (ev: any) => {
          let interim = "";
          for (let i = ev.resultIndex; i < ev.results.length; i++) {
            const txt = String(ev.results[i][0]?.transcript || "");
            if (ev.results[i].isFinal) finalTranscript += txt;
            else interim += txt;
          }
          this.chatInput.value = (finalTranscript + interim).trim();
          if (this.panelCaption) {
            this.panelCaption.textContent = `LISTENING: ${(finalTranscript + interim).trim() || "..."}`;
          }
        };

        rec.onerror = (ev: any) => {
          this.setListeningUI(false);
          this.pttRec = null;
          if (ev.error && ev.error !== "no-speech" && ev.error !== "aborted") {
            this.appendSystemNotice(`Voice recognition error: ${ev.error}`);
          }
        };

        rec.onend = () => {
          this.setListeningUI(false);
          this.pttRec = null;
          const spoken = (finalTranscript || this.chatInput.value).trim();
          if (spoken) {
            this.chatInput.value = "";
            void this.handleSpokenTranscript(spoken);
          }
          // If user opened PiP while PTT was finishing, seamlessly arm PiP hands-free mic now!
          if (this.pip.isActive() && !this.continuousVoice.isActive()) {
            void this.continuousVoice.start(false).then((r) => {
              if (r.ok) {
                this.pipAutoMicActive = true;
                this.syncHandsFreeButtons();
              }
            });
          } else if (this.wakeEnabled) {
            void this.startWakeListening();
          }
        };

        rec.start();
        return;
      } catch {
        this.pttRec = null;
        this.setListeningUI(false);
      }
    }

    // 4. Fallback: MediaRecorder -> backend Whisper STT (/api/voice/transcribe)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      this.audioChunks = [];
      const rec = new MediaRecorder(stream);
      this.mediaRecorder = rec;
      this.setListeningUI(true);

      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) this.audioChunks.push(ev.data);
      };
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        this.setListeningUI(false);
        const blob = new Blob(this.audioChunks, { type: "audio/webm" });
        const form = new FormData();
        form.append("file", blob, "voice.webm");
        try {
          const resp = await fetch("/api/voice/transcribe", { method: "POST", body: form });
          const data = await resp.json();
          if (!data.ok && data.error) {
            this.appendSystemNotice(`Voice STT notice: ${data.error}`);
          }
        } catch {
          // ignore network errors
        }
        if (this.wakeEnabled) void this.startWakeListening();
      };
      rec.start();
    } catch (err: any) {
      this.setListeningUI(false);
      this.appendSystemNotice(`Microphone error: ${err?.message || err}`);
    }
  }

  private async startWakeListening(): Promise<void> {
    if (!window.isSecureContext) {
      this.httpsBanner.hidden = false;
      this.wakeEnabled = false;
      return;
    }
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      this.appendSystemNotice("Continuous wake-word speech recognition is unavailable in this browser; use MIC.");
      this.wakeEnabled = false;
      return;
    }
    try {
      const rec = new SR();
      rec.continuous = true;
      rec.interimResults = false;
      rec.lang = "en-US";
      rec.onresult = (ev: any) => {
        const last = ev.results[ev.results.length - 1];
        if (!last?.isFinal) return;
        const transcript = String(last[0]?.transcript || "").trim();
        if (transcript.toLowerCase().includes("hal")) {
          void this.sendChat(transcript, null);
        }
      };
      rec.onend = () => {
        if (this.wakeEnabled && !this.isListening) {
          window.setTimeout(() => void this.startWakeListening(), 700);
        }
      };
      this.wakeRec = rec;
      rec.start();
    } catch {
      // ignore if already running
    }
  }

  private stopWakeListening(): void {
    try {
      this.wakeRec?.stop();
    } catch {
      // ignore
    }
    this.wakeRec = null;
  }
}

new HALApp();
