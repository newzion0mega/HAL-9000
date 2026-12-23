/**
 * Active Client Device Sensor, Camera, & Microphone Telemetry Collector.
 *
 * Discovers whatever cameras, microphones, speakers, battery, network, gyroscope,
 * accelerometer, and optional GPS exist on the connected phone/tablet/PC, streams
 * them live into HAL's 12-screen telemetry & LLM context, and provides privacy-first
 * client camera capture with a hard kill switch.
 */

export interface MediaDeviceInfoLite {
  id: string;
  label: string;
}

export interface DeviceSensorSnapshot {
  client_id: string;
  device_name: string;
  platform: string;
  is_mobile: boolean;
  secure_context: boolean;
  cameras: MediaDeviceInfoLite[];
  mics: MediaDeviceInfoLite[];
  speakers: MediaDeviceInfoLite[];
  camera_live: boolean;
  screen_share_live: boolean;
  active_camera_label: string;
  facing_mode: "user" | "environment";
  client_presence: boolean;
  mic_permission: string;
  cam_permission: string;
  mic_active: boolean;
  mic_level_pct: number;
  battery: { level_pct?: number; charging?: boolean };
  network: { effective_type?: string; downlink_mbps?: number; rtt_ms?: number; online: boolean };
  orientation: { alpha?: number; beta?: number; gamma?: number };
  motion: { ax?: number; ay?: number; az?: number; magnitude?: number };
  geolocation: { lat?: number; lon?: number; accuracy_m?: number; speed_mps?: number | null };
  screen: { width: number; height: number; dpr: number; touch_points: number; cores: number; memory_gb: number | null };
  pip_active: boolean;
}

function getOrCreateClientId(): string {
  const key = "hal9000_client_id";
  let cid = "";
  try {
    cid = localStorage.getItem(key) || "";
    if (!cid) {
      cid = "DEV-" + Math.random().toString(36).slice(2, 10).toUpperCase();
      localStorage.setItem(key, cid);
    }
  } catch {
    cid = "DEV-" + Math.random().toString(36).slice(2, 10).toUpperCase();
  }
  return cid;
}

function detectDeviceName(): { name: string; platform: string; isMobile: boolean } {
  const ua = navigator.userAgent || "";
  if (/iPhone/i.test(ua)) return { name: "iPhone", platform: "iOS", isMobile: true };
  if (/iPad/i.test(ua)) return { name: "iPad", platform: "iPadOS", isMobile: true };
  if (/Android/i.test(ua)) {
    const m = ua.match(/Android[^;]*;\s*([^)]+)\)/i);
    const model = m?.[1]?.replace(/Build\/.*$/, "").trim();
    return { name: model || "Android Phone", platform: "Android", isMobile: true };
  }
  if (/Windows/i.test(ua)) return { name: "Windows Workstation", platform: "Windows", isMobile: false };
  if (/Mac OS X/i.test(ua)) return { name: "macOS Device", platform: "macOS", isMobile: false };
  return { name: "Web Terminal", platform: navigator.platform || "Web", isMobile: navigator.maxTouchPoints > 1 };
}

export class DeviceSensorManager {
  private snapshot: DeviceSensorSnapshot;
  private onUpdate: (snap: DeviceSensorSnapshot) => void;

  // Client camera state (privacy-first: tracks explicitly stopped on kill)
  private camStream: MediaStream | null = null;
  private camVideo: HTMLVideoElement;
  private previewVideoEl: HTMLVideoElement | null = null;
  private motionCanvas: HTMLCanvasElement;
  private motionCtx: CanvasRenderingContext2D | null;
  private prevLuma: Uint8Array | null = null;
  private presenceTimer: number | null = null;

  // Client screen-share stream (lets HAL see phone/client screen even while popped out in PiP)
  private screenStream: MediaStream | null = null;
  private screenVideo: HTMLVideoElement;

  // Live mic meter state
  private micStream: MediaStream | null = null;
  private micCtx: AudioContext | null = null;
  private micAnalyser: AnalyserNode | null = null;
  private micBuf: Uint8Array<ArrayBuffer> | null = null;

  private geoWatchId: number | null = null;
  private pushTimer: number | null = null;
  private orientationBound = false;
  private motionBound = false;

  constructor(onUpdate: (snap: DeviceSensorSnapshot) => void) {
    this.onUpdate = onUpdate;
    const info = detectDeviceName();
    this.snapshot = {
      client_id: getOrCreateClientId(),
      device_name: info.name,
      platform: info.platform,
      is_mobile: info.isMobile,
      secure_context: Boolean(window.isSecureContext),
      cameras: [],
      mics: [],
      speakers: [],
      camera_live: false,
      screen_share_live: false,
      active_camera_label: "",
      facing_mode: info.isMobile ? "environment" : "user",
      client_presence: false,
      mic_permission: "prompt",
      cam_permission: "prompt",
      mic_active: false,
      mic_level_pct: 0,
      battery: {},
      network: { online: navigator.onLine },
      orientation: {},
      motion: {},
      geolocation: {},
      screen: {
        width: window.screen.width,
        height: window.screen.height,
        dpr: window.devicePixelRatio || 1,
        touch_points: navigator.maxTouchPoints || 0,
        cores: navigator.hardwareConcurrency || 0,
        memory_gb: (navigator as any).deviceMemory ?? null,
      },
      pip_active: false,
    };

    // Hidden internal video element for client camera snapshots & local presence detection
    this.camVideo = document.createElement("video");
    this.camVideo.muted = true;
    this.camVideo.playsInline = true;
    this.camVideo.autoplay = true;

    this.screenVideo = document.createElement("video");
    this.screenVideo.muted = true;
    this.screenVideo.playsInline = true;
    this.screenVideo.autoplay = true;

    this.motionCanvas = document.createElement("canvas");
    this.motionCanvas.width = 32;
    this.motionCanvas.height = 24;
    this.motionCtx = this.motionCanvas.getContext("2d", { willReadFrequently: true });

    void this.initPassiveSensors();
    this.startHeartbeat();
  }

  public getSnapshot(): DeviceSensorSnapshot {
    this.updateNetwork();
    this.updateMicLevel();
    return { ...this.snapshot };
  }

  public setPipActive(active: boolean): void {
    this.snapshot.pip_active = active;
    this.emitNow();
  }

  public attachPreviewVideo(el: HTMLVideoElement | null): void {
    this.previewVideoEl = el;
    if (el && this.camStream) {
      el.srcObject = this.camStream;
      void el.play().catch(() => {});
    }
  }

  public isCameraLive(): boolean {
    return this.snapshot.camera_live && Boolean(this.camStream);
  }

  public isScreenShareLive(): boolean {
    return this.snapshot.screen_share_live && Boolean(this.screenStream);
  }

  public supportsDisplayCapture(): boolean {
    return Boolean(window.isSecureContext && navigator.mediaDevices && typeof navigator.mediaDevices.getDisplayMedia === "function");
  }

  /** Start or stop a live client screen-share stream (for hands-free screen vision even while in PiP). */
  public async toggleScreenShare(): Promise<{ ok: boolean; active: boolean; error?: string }> {
    if (this.isScreenShareLive()) {
      this.stopScreenShare();
      return { ok: true, active: false };
    }
    if (!this.supportsDisplayCapture()) {
      return {
        ok: false,
        active: false,
        error: "Live screen sharing (getDisplayMedia) is not supported by this mobile browser; use SCREEN to pick a screenshot instead.",
      };
    }
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: { ideal: 5, max: 15 } },
        audio: false,
      });
      this.screenStream = stream;
      this.snapshot.screen_share_live = true;
      const track = stream.getVideoTracks()[0];
      if (track) {
        track.addEventListener("ended", () => this.stopScreenShare());
      }
      this.screenVideo.srcObject = stream;
      await this.screenVideo.play().catch(() => {});
      this.emitNow();
      return { ok: true, active: true };
    } catch (err: any) {
      this.stopScreenShare();
      return { ok: false, active: false, error: err?.message || String(err) };
    }
  }

  public stopScreenShare(): void {
    if (this.screenStream) {
      this.screenStream.getTracks().forEach((t) => t.stop());
      this.screenStream = null;
    }
    this.screenVideo.srcObject = null;
    this.snapshot.screen_share_live = false;
    this.emitNow();
  }

  /** Capture a JPEG snapshot of the client's own screen (reuses active screen share if live, else prompts once). */
  public async captureClientScreenBase64(): Promise<{ b64: string | null; unsupported?: boolean; error?: string }> {
    let openedTemporarily = false;
    if (!this.isScreenShareLive()) {
      if (!this.supportsDisplayCapture()) {
        return { b64: null, unsupported: true, error: "getDisplayMedia not supported on this mobile browser" };
      }
      const res = await this.toggleScreenShare();
      if (!res.ok) return { b64: null, error: res.error };
      openedTemporarily = true;
      await new Promise((r) => setTimeout(r, 350));
    }

    try {
      const vw = this.screenVideo.videoWidth || 720;
      const vh = this.screenVideo.videoHeight || 1280;
      const scale = Math.min(1, 1080 / Math.max(vw, vh));
      const w = Math.max(160, Math.round(vw * scale));
      const h = Math.max(160, Math.round(vh * scale));
      const cvs = document.createElement("canvas");
      cvs.width = w;
      cvs.height = h;
      const ctx = cvs.getContext("2d");
      if (!ctx) return { b64: null, error: "Canvas context unavailable" };
      ctx.drawImage(this.screenVideo, 0, 0, w, h);
      const dataUrl = cvs.toDataURL("image/jpeg", 0.82);
      return { b64: dataUrl.split(",")[1] || null };
    } finally {
      if (openedTemporarily) {
        this.stopScreenShare();
      }
    }
  }

  private async initPassiveSensors(): Promise<void> {
    // 1. Battery API (Android Chrome / Desktop Chromium)
    try {
      const getBattery = (navigator as any).getBattery;
      if (typeof getBattery === "function") {
        const batt = await getBattery.call(navigator);
        const syncBatt = () => {
          this.snapshot.battery = {
            level_pct: Math.round((batt.level ?? 0) * 100),
            charging: Boolean(batt.charging),
          };
        };
        syncBatt();
        batt.addEventListener?.("levelchange", syncBatt);
        batt.addEventListener?.("chargingchange", syncBatt);
      }
    } catch {
      // Unsupported on iOS Safari
    }

    // 2. Network Information API
    this.updateNetwork();
    window.addEventListener("online", () => this.updateNetwork());
    window.addEventListener("offline", () => this.updateNetwork());

    // 3. Permission queries (non-prompting)
    await this.refreshPermissions();

    // 4. Enumerate connected cameras, microphones & speakers
    await this.enumerateHardware();
    navigator.mediaDevices?.addEventListener?.("devicechange", () => {
      void this.enumerateHardware();
    });

    // 5. Bind orientation & motion automatically if OS doesn't gate behind requestPermission()
    if (typeof (DeviceOrientationEvent as any)?.requestPermission !== "function") {
      this.bindOrientation();
    }
    if (typeof (DeviceMotionEvent as any)?.requestPermission !== "function") {
      this.bindMotion();
    }
  }

  private updateNetwork(): void {
    const conn = (navigator as any).connection || (navigator as any).mozConnection || (navigator as any).webkitConnection;
    this.snapshot.network = {
      online: navigator.onLine,
      effective_type: conn?.effectiveType || conn?.type || undefined,
      downlink_mbps: typeof conn?.downlink === "number" ? Number(conn.downlink.toFixed(1)) : undefined,
      rtt_ms: typeof conn?.rtt === "number" ? conn.rtt : undefined,
    };
  }

  public async refreshPermissions(): Promise<void> {
    if (!navigator.permissions?.query) return;
    for (const [name, field] of [
      ["microphone", "mic_permission"],
      ["camera", "cam_permission"],
    ] as const) {
      try {
        const res = await navigator.permissions.query({ name: name as PermissionName });
        (this.snapshot as any)[field] = res.state;
        res.onchange = () => {
          (this.snapshot as any)[field] = res.state;
          this.emitNow();
        };
      } catch {
        // Safari does not support querying camera/microphone permission status
      }
    }
  }

  public async enumerateHardware(): Promise<void> {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      this.snapshot.cameras = devices
        .filter((d) => d.kind === "videoinput")
        .map((d, idx) => ({ id: d.deviceId, label: d.label || `Optical Sensor ${idx + 1}` }));
      this.snapshot.mics = devices
        .filter((d) => d.kind === "audioinput")
        .map((d, idx) => ({ id: d.deviceId, label: d.label || `Audio Input ${idx + 1}` }));
      this.snapshot.speakers = devices
        .filter((d) => d.kind === "audiooutput")
        .map((d, idx) => ({ id: d.deviceId, label: d.label || `Audio Output ${idx + 1}` }));
    } catch {
      // ignore in insecure context
    }
  }

  private bindOrientation(): void {
    if (this.orientationBound) return;
    this.orientationBound = true;
    window.addEventListener("deviceorientation", (ev) => {
      if (ev.alpha === null && ev.beta === null && ev.gamma === null) return;
      this.snapshot.orientation = {
        alpha: ev.alpha !== null ? Math.round(ev.alpha) : undefined,
        beta: ev.beta !== null ? Math.round(ev.beta) : undefined,
        gamma: ev.gamma !== null ? Math.round(ev.gamma) : undefined,
      };
    });
  }

  private bindMotion(): void {
    if (this.motionBound) return;
    this.motionBound = true;
    window.addEventListener("devicemotion", (ev) => {
      const acc = ev.accelerationIncludingGravity || ev.acceleration;
      if (!acc) return;
      const ax = Number((acc.x ?? 0).toFixed(2));
      const ay = Number((acc.y ?? 0).toFixed(2));
      const az = Number((acc.z ?? 0).toFixed(2));
      const mag = Number(Math.sqrt(ax * ax + ay * ay + az * az).toFixed(2));
      this.snapshot.motion = { ax, ay, az, magnitude: mag };
    });
  }

  /**
   * Must be called directly inside a user tap/click gesture so iOS Safari and Android Chrome
   * cleanly prompt for Mic, Gyroscope, Accelerometer, and unlock full device labels.
   */
  public async requestAllDevicePermissions(): Promise<{ ok: boolean; messages: string[] }> {
    const messages: string[] = [];
    if (!window.isSecureContext) {
      return {
        ok: false,
        messages: ["Browser requires HTTPS for Microphone, Camera, and Sensors. Switch to HTTPS (:9443)."],
      };
    }

    // 1. Microphone permission + live VU meter
    if (navigator.mediaDevices?.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        this.snapshot.mic_permission = "granted";
        this.attachMicMeter(stream);
        messages.push("Microphone permission granted.");
      } catch (err: any) {
        this.snapshot.mic_permission = "denied";
        messages.push(`Microphone denied: ${err?.message || err}`);
      }
    } else {
      messages.push("mediaDevices API unavailable in this browser context.");
    }

    // 2. iOS 13+ Orientation & Motion explicit permission
    try {
      const reqOri = (DeviceOrientationEvent as any)?.requestPermission;
      if (typeof reqOri === "function") {
        const res = await reqOri();
        if (res === "granted") {
          this.bindOrientation();
          messages.push("Gyroscope enabled.");
        }
      } else {
        this.bindOrientation();
      }
    } catch {
      // ignore
    }

    try {
      const reqMot = (DeviceMotionEvent as any)?.requestPermission;
      if (typeof reqMot === "function") {
        const res = await reqMot();
        if (res === "granted") {
          this.bindMotion();
          messages.push("Accelerometer enabled.");
        }
      } else {
        this.bindMotion();
      }
    } catch {
      // ignore
    }

    await this.enumerateHardware();
    this.emitNow();
    return { ok: this.snapshot.mic_permission === "granted", messages };
  }

  private attachMicMeter(stream: MediaStream): void {
    this.stopMicMeter();
    try {
      this.micStream = stream;
      const ctx = new AudioContext();
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      this.micCtx = ctx;
      this.micAnalyser = analyser;
      this.micBuf = new Uint8Array(new ArrayBuffer(analyser.fftSize));
      this.snapshot.mic_active = true;
    } catch {
      this.snapshot.mic_active = false;
    }
  }

  private updateMicLevel(): void {
    if (!this.micAnalyser || !this.micBuf) {
      this.snapshot.mic_level_pct = 0;
      return;
    }
    this.micAnalyser.getByteTimeDomainData(this.micBuf);
    let sum = 0;
    for (let i = 0; i < this.micBuf.length; i++) {
      const v = (this.micBuf[i] - 128) / 128;
      sum += v * v;
    }
    const rms = Math.sqrt(sum / this.micBuf.length);
    this.snapshot.mic_level_pct = Math.min(100, Math.round(rms * 280));
  }

  public stopMicMeter(): void {
    if (this.micStream) {
      this.micStream.getTracks().forEach((t) => t.stop());
      this.micStream = null;
    }
    if (this.micCtx) {
      void this.micCtx.close().catch(() => {});
      this.micCtx = null;
    }
    this.micAnalyser = null;
    this.micBuf = null;
    this.snapshot.mic_active = false;
    this.snapshot.mic_level_pct = 0;
  }

  public requestGeolocation(): void {
    if (!navigator.geolocation) return;
    if (this.geoWatchId !== null) {
      navigator.geolocation.clearWatch(this.geoWatchId);
    }
    this.geoWatchId = navigator.geolocation.watchPosition(
      (pos) => {
        this.snapshot.geolocation = {
          lat: Number(pos.coords.latitude.toFixed(5)),
          lon: Number(pos.coords.longitude.toFixed(5)),
          accuracy_m: Math.round(pos.coords.accuracy),
          speed_mps: pos.coords.speed,
        };
        this.emitNow();
      },
      () => {},
      { enableHighAccuracy: false, maximumAge: 10000, timeout: 10000 }
    );
  }

  /**
   * Privacy-First Client Camera: opens device camera, runs local motion/presence check in RAM,
   * never saves raw frames, and releases all tracks immediately on killCamera().
   */
  public async enableCamera(facingMode?: "user" | "environment"): Promise<{ ok: boolean; error?: string }> {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      return { ok: false, error: "Camera requires HTTPS (:9443) on mobile browsers." };
    }
    this.killCamera();
    const facing = facingMode || this.snapshot.facing_mode;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: facing }, width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      this.camStream = stream;
      const track = stream.getVideoTracks()[0];
      this.snapshot.facing_mode = facing;
      this.snapshot.active_camera_label = track?.label || `${facing} camera`;
      this.snapshot.cam_permission = "granted";
      this.snapshot.camera_live = true;

      this.camVideo.srcObject = stream;
      await this.camVideo.play().catch(() => {});
      if (this.previewVideoEl) {
        this.previewVideoEl.srcObject = stream;
        await this.previewVideoEl.play().catch(() => {});
      }

      await this.enumerateHardware();
      this.startPresenceDetector();
      this.emitNow();
      return { ok: true };
    } catch (err: any) {
      this.snapshot.cam_permission = "denied";
      this.snapshot.camera_live = false;
      this.emitNow();
      return { ok: false, error: err?.message || String(err) };
    }
  }

  public async flipCamera(): Promise<{ ok: boolean; error?: string }> {
    const next: "user" | "environment" = this.snapshot.facing_mode === "user" ? "environment" : "user";
    return this.enableCamera(next);
  }

  public killCamera(): void {
    if (this.presenceTimer !== null) {
      clearInterval(this.presenceTimer);
      this.presenceTimer = null;
    }
    if (this.camStream) {
      this.camStream.getTracks().forEach((t) => t.stop());
      this.camStream = null;
    }
    this.camVideo.srcObject = null;
    if (this.previewVideoEl) {
      this.previewVideoEl.srcObject = null;
    }
    this.prevLuma = null;
    this.snapshot.camera_live = false;
    this.snapshot.client_presence = false;
    this.snapshot.active_camera_label = "";
    this.emitNow();
  }

  private startPresenceDetector(): void {
    if (this.presenceTimer !== null) clearInterval(this.presenceTimer);
    this.presenceTimer = window.setInterval(() => {
      if (!this.camStream || !this.motionCtx || this.camVideo.readyState < 2) return;
      this.motionCtx.drawImage(this.camVideo, 0, 0, 32, 24);
      const pixels = this.motionCtx.getImageData(0, 0, 32, 24).data;
      const luma = new Uint8Array(32 * 24);
      for (let i = 0, j = 0; i < pixels.length; i += 4, j++) {
        luma[j] = (pixels[i] * 77 + pixels[i + 1] * 150 + pixels[i + 2] * 29) >> 8;
      }
      if (this.prevLuma) {
        let diff = 0;
        for (let i = 0; i < luma.length; i++) {
          diff += Math.abs(luma[i] - this.prevLuma[i]);
        }
        const avgDiff = diff / luma.length;
        this.snapshot.client_presence = avgDiff > 3.2;
      }
      this.prevLuma = luma;
    }, 800);
  }

  /** Capture a single on-demand JPEG frame (base64, no data URL prefix) for LM Studio VLM. */
  public async captureCameraSnapshotBase64(): Promise<{ b64: string | null; error?: string }> {
    let openedTemporarily = false;
    if (!this.isCameraLive()) {
      const res = await this.enableCamera();
      if (!res.ok) return { b64: null, error: res.error };
      openedTemporarily = true;
      await new Promise((r) => setTimeout(r, 350));
    }

    try {
      const w = Math.min(800, this.camVideo.videoWidth || 640);
      const h = Math.min(600, this.camVideo.videoHeight || 480);
      const cvs = document.createElement("canvas");
      cvs.width = w;
      cvs.height = h;
      const ctx = cvs.getContext("2d");
      if (!ctx) return { b64: null, error: "Canvas context unavailable" };
      ctx.drawImage(this.camVideo, 0, 0, w, h);
      const dataUrl = cvs.toDataURL("image/jpeg", 0.82);
      const b64 = dataUrl.split(",")[1] || null;
      return { b64 };
    } finally {
      if (openedTemporarily) {
        this.killCamera();
      }
    }
  }

  private emitNow(): void {
    this.onUpdate(this.getSnapshot());
  }

  private startHeartbeat(): void {
    if (this.pushTimer !== null) clearInterval(this.pushTimer);
    this.pushTimer = window.setInterval(() => {
      this.emitNow();
    }, 2000);
  }

  public destroy(): void {
    if (this.pushTimer !== null) clearInterval(this.pushTimer);
    if (this.geoWatchId !== null) navigator.geolocation?.clearWatch(this.geoWatchId);
    this.killCamera();
    this.stopScreenShare();
    this.stopMicMeter();
  }
}
