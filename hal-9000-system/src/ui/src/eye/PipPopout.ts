/**
 * Movie-Accurate Rectangular Picture-in-Picture (PiP) Pop-Out Controller for HAL 9000.
 *
 * Streams the vertical rectangular HALPanelCanvas (300 x 620 — exact 2001 wall-panel
 * proportion) into a <video> element via canvas.captureStream(30) so HAL maintains
 * his iconic rectangular movie silhouette in BOTH Mobile Video PiP and Desktop PiP.
 *
 * Mobile PiP PTT Support:
 *  - Registers Chrome's native PiP Microphone button (`togglemicrophone`) + Camera button (`togglecamera`)
 *  - Maps BOTH `play` and `pause` MediaSession actions to toggle PTT (immediately keeping
 *    the live animated HAL panel playing), so tapping the center PiP button on any phone
 *    triggers Push-to-Talk!
 *  - Desktop Document PiP renders the vertical rectangular HAL panel + tactile PTT / CAM / SCREEN / STOP buttons.
 */

export interface PipCallbacks {
  onStateChange: (active: boolean) => void;
  onVoiceTrigger: () => void;
  onCameraInspect: () => void;
  onScreenInspect: () => void;
  onStandDown: () => void;
}

export class HALPipPopout {
  private sourceCanvas: HTMLCanvasElement;
  private pipVideo: HTMLVideoElement;
  private callbacks: PipCallbacks;
  private streamAttached = false;
  private docPipWindow: Window | null = null;
  private docPttBtn: HTMLButtonElement | null = null;
  private active = false;
  private lastVoiceTriggerMs = 0;

  constructor(sourceCanvas: HTMLCanvasElement, pipVideo: HTMLVideoElement, callbacks: PipCallbacks) {
    this.sourceCanvas = sourceCanvas;
    this.pipVideo = pipVideo;
    this.callbacks = callbacks;

    this.pipVideo.muted = true;
    this.pipVideo.playsInline = true;
    this.pipVideo.autoplay = true;

    this.pipVideo.addEventListener("enterpictureinpicture", () => this.setActive(true));
    this.pipVideo.addEventListener("leavepictureinpicture", () => this.setActive(false));
    this.pipVideo.addEventListener("webkitpresentationmodechanged", () => {
      const mode = (this.pipVideo as any).webkitPresentationMode;
      this.setActive(mode === "picture-in-picture");
    });

    // Keep PiP video playing cleanly if Android pauses it during minimize transition
    // (NEVER launch SpeechRecognition from a passive <video> pause event — avoids Android tab crash!)
    this.pipVideo.addEventListener("pause", () => {
      if (this.active && !document.hidden) {
        this.keepPipPlaying();
      }
    });

    this.setupMediaSession();
  }

  private triggerPttFromPip(): void {
    const now = Date.now();
    if (now - this.lastVoiceTriggerMs < 450) {
      this.keepPipPlaying();
      return;
    }
    this.lastVoiceTriggerMs = now;
    this.keepPipPlaying();
    this.callbacks.onVoiceTrigger();
  }

  public isActive(): boolean {
    return this.active;
  }

  public syncMicState(listening: boolean): void {
    if (this.docPttBtn) {
      this.docPttBtn.textContent = listening ? "LISTENING..." : "PTT (TALK)";
      this.docPttBtn.style.background = listening ? "#c8141b" : "#1e5aa8";
      this.docPttBtn.style.borderColor = listening ? "#ffd84d" : "#8ab4f8";
    }
    if ("mediaSession" in navigator) {
      try {
        (navigator.mediaSession as any).setMicrophoneActive?.(listening);
      } catch {
        // Not supported in all browsers
      }
    }
  }

  public syncCameraState(camLive: boolean): void {
    if ("mediaSession" in navigator) {
      try {
        (navigator.mediaSession as any).setCameraActive?.(camLive);
      } catch {
        // Not supported in all browsers
      }
    }
  }

  private setActive(val: boolean): void {
    this.active = val;
    this.callbacks.onStateChange(val);
  }

  private keepPipPlaying(): void {
    if (this.pipVideo.paused) {
      void this.pipVideo.play().catch(() => {});
    }
    if ("mediaSession" in navigator) {
      try {
        navigator.mediaSession.playbackState = "playing";
      } catch {
        // ignore
      }
    }
  }

  private setupMediaSession(): void {
    if (!("mediaSession" in navigator)) return;
    const ms = navigator.mediaSession as any;
    try {
      ms.metadata = new MediaMetadata({
        title: "HAL 9000",
        artist: "Tap Mic or Play/Pause for PTT",
        album: "Discovery One",
        artwork: [{ src: "/hal-icon.svg", sizes: "256x256", type: "image/svg+xml" }],
      });
    } catch {
      // ignore
    }

    const safeSet = (action: string, fn: () => void) => {
      try {
        ms.setActionHandler(action, fn);
      } catch {
        // browser does not support this specific action
      }
    };

    // Chrome Auto-PiP: automatically pops HAL out when switching apps / swiping Home!
    safeSet("enterpictureinpicture", () => {
      void this.togglePopout();
    });

    // Native Chrome Video Conferencing PiP buttons (shows real Mic & Camera icons where supported)
    safeSet("togglemicrophone", () => this.triggerPttFromPip());
    safeSet("togglecamera", () => {
      this.keepPipPlaying();
      this.callbacks.onCameraInspect();
    });

    // Keep PiP video playing cleanly on Play/Pause without crashing backgrounded Android Chrome
    safeSet("play", () => {
      this.keepPipPlaying();
      this.callbacks.onVoiceTrigger();
    });
    safeSet("pause", () => {
      this.keepPipPlaying();
    });

    // Side transport buttons on Mobile PiP -> Camera & Screen
    safeSet("nexttrack", () => {
      this.keepPipPlaying();
      this.callbacks.onCameraInspect();
    });
    safeSet("previoustrack", () => {
      this.keepPipPlaying();
      this.callbacks.onScreenInspect();
    });
    safeSet("hangup", () => {
      this.callbacks.onStandDown();
    });
  }

  /** Prime the rectangular panel canvas->video stream at 15 FPS so PiP stays light & stable on mobile. */
  public async primeStream(): Promise<boolean> {
    if (this.streamAttached && !this.pipVideo.paused) return true;
    const capture = (this.sourceCanvas as any).captureStream;
    if (typeof capture !== "function") return false;
    try {
      if (!this.streamAttached) {
        const stream: MediaStream = capture.call(this.sourceCanvas, 15);
        this.pipVideo.srcObject = stream;
        this.streamAttached = true;
      }
      await this.pipVideo.play();
      this.keepPipPlaying();
      return true;
    } catch {
      return false;
    }
  }

  public async togglePopout(): Promise<{ ok: boolean; mode?: string; message?: string }> {
    // 1. Close if already open
    if (this.docPipWindow && !this.docPipWindow.closed) {
      this.docPipWindow.close();
      this.docPipWindow = null;
      this.docPttBtn = null;
      this.setActive(false);
      return { ok: true, mode: "closed" };
    }
    if (document.pictureInPictureElement) {
      await document.exitPictureInPicture();
      this.setActive(false);
      return { ok: true, mode: "closed" };
    }
    if ((this.pipVideo as any).webkitPresentationMode === "picture-in-picture") {
      (this.pipVideo as any).webkitSetPresentationMode("inline");
      this.setActive(false);
      return { ok: true, mode: "closed" };
    }

    // 2. Desktop Chromium Document PiP: authentic tall rectangular HAL 9000 panel + interactive PTT/CAM/SCREEN/STOP!
    const docPip = (window as any).documentPictureInPicture;
    if (docPip?.requestWindow && !/Android|iPhone|iPad/i.test(navigator.userAgent)) {
      try {
        const pipWin: Window = await docPip.requestWindow({ width: 248, height: 540 });
        this.docPipWindow = pipWin;
        pipWin.document.body.style.cssText =
          "margin:0;background:#07080a;color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:space-between;gap:8px;height:100vh;font-family:monospace;padding:8px;box-sizing:border-box;";

        const ready = await this.primeStream();
        if (ready && this.pipVideo.srcObject) {
          const vid = pipWin.document.createElement("video");
          vid.srcObject = this.pipVideo.srcObject;
          vid.muted = true;
          vid.autoplay = true;
          vid.playsInline = true;
          vid.style.cssText =
            "width:210px;height:434px;object-fit:contain;border-radius:6px;cursor:pointer;display:block;";
          vid.title = "Click HAL to toggle Push-to-Talk";
          vid.onclick = () => this.callbacks.onVoiceTrigger();
          pipWin.document.body.appendChild(vid);
        }

        const makeBtn = (label: string, bg: string, border: string, onClick: () => void) => {
          const b = pipWin.document.createElement("button");
          b.textContent = label;
          b.style.cssText = `padding:8px 6px;background:${bg};color:#fff;border:1px solid ${border};border-radius:4px;cursor:pointer;font-family:monospace;font-size:11px;flex:1;`;
          b.onclick = onClick;
          return b;
        };

        const pttBtn = makeBtn("PTT (TALK)", "#1e5aa8", "#8ab4f8", () => this.callbacks.onVoiceTrigger());
        this.docPttBtn = pttBtn;

        const row1 = pipWin.document.createElement("div");
        row1.style.cssText = "display:flex;gap:5px;width:100%;";
        row1.append(pttBtn);

        const row2 = pipWin.document.createElement("div");
        row2.style.cssText = "display:flex;gap:5px;width:100%;";
        row2.append(
          makeBtn("CAM", "#144d31", "#47e38c", () => this.callbacks.onCameraInspect()),
          makeBtn("SCREEN", "#1a3a5c", "#6be5ff", () => this.callbacks.onScreenInspect()),
          makeBtn("STOP", "#8f1116", "#ff4f55", () => this.callbacks.onStandDown())
        );

        pipWin.document.body.append(row1, row2);

        pipWin.addEventListener("pagehide", () => {
          this.docPipWindow = null;
          this.docPttBtn = null;
          this.setActive(false);
        });
        this.setActive(true);
        return { ok: true, mode: "document-pip" };
      } catch {
        // Fall through to standard Video PiP
      }
    }

    // 3. Universal Mobile & Desktop Video Picture-in-Picture (maintains exact 300x620 rectangular HAL panel shape!)
    const ready = await this.primeStream();
    if (!ready) {
      return {
        ok: false,
        message: "Unable to start rectangular HAL video stream for Picture-in-Picture.",
      };
    }

    if (typeof (this.pipVideo as any).requestPictureInPicture === "function") {
      try {
        await (this.pipVideo as any).requestPictureInPicture();
        this.keepPipPlaying();
        this.setActive(true);
        return { ok: true, mode: "video-pip" };
      } catch (err: any) {
        return {
          ok: false,
          message: `Picture-in-Picture blocked: ${err?.message || err}. Tap HAL once first and try again.`,
        };
      }
    }

    if (typeof (this.pipVideo as any).webkitSetPresentationMode === "function") {
      try {
        (this.pipVideo as any).webkitSetPresentationMode("picture-in-picture");
        this.keepPipPlaying();
        this.setActive(true);
        return { ok: true, mode: "webkit-pip" };
      } catch (err: any) {
        return { ok: false, message: `iOS PiP error: ${err?.message || err}` };
      }
    }

    return {
      ok: false,
      message: "This browser does not support Picture-in-Picture.",
    };
  }
}
