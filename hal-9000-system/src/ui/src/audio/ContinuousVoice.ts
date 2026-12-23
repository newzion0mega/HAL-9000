/**
 * Echo-Immune Hands-Free Continuous Voice Engine (getUserMedia + Web Audio VAD + Server faster-whisper).
 *
 * Android Chrome / iOS Safari hardened:
 *  - Connects AnalyserNode -> GainNode(0) -> audioCtx.destination so Android Chrome actively pulls audio frames.
 *  - Uses 32-bit float time-domain samples (`getFloatTimeDomainData`) with an Android-AEC-friendly threshold.
 *  - Auto-pauses while HAL's Piper TTS is playing (+ 700ms tail) so HAL never hears himself.
 *  - Surfaces live mic level % and explicit errors (never silently swallows MediaRecorder/network failures).
 */

export type ContinuousVoiceState = "off" | "armed" | "capturing" | "transcribing";

export interface ContinuousVoiceCallbacks {
  isHalSpeaking: () => boolean;
  onStateChange: (state: ContinuousVoiceState) => void;
  onLevel?: (levelPct: number) => void;
  onTranscript: (transcript: string) => void;
  onError: (message: string) => void;
}

function pickSupportedMime(): { mimeType: string; ext: string } {
  const candidates = [
    { mimeType: "audio/webm;codecs=opus", ext: "webm" },
    { mimeType: "audio/webm", ext: "webm" },
    { mimeType: "audio/mp4", ext: "mp4" },
    { mimeType: "audio/ogg;codecs=opus", ext: "ogg" },
  ];
  if (typeof MediaRecorder !== "undefined" && typeof MediaRecorder.isTypeSupported === "function") {
    for (const c of candidates) {
      if (MediaRecorder.isTypeSupported(c.mimeType)) return c;
    }
  }
  return { mimeType: "", ext: "webm" };
}

export class ContinuousVoiceEngine {
  private callbacks: ContinuousVoiceCallbacks;
  private stream: MediaStream | null = null;
  private audioCtx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private floatBuf: Float32Array<ArrayBuffer> | null = null;
  private recorder: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private mime = pickSupportedMime();

  private active = false;
  private requireWakeWord = false;
  private state: ContinuousVoiceState = "off";
  private vadTimer: number | null = null;

  private noiseFloor = 0.004;
  private speechFrames = 0;
  private capturing = false;
  private captureStartedAt = 0;
  private lastVoiceAt = 0;
  private lastHalSpokeAt = 0;
  private inFlight = false;
  private lastLevelEmit = 0;

  constructor(callbacks: ContinuousVoiceCallbacks) {
    this.callbacks = callbacks;
  }

  public isActive(): boolean {
    return this.active;
  }

  public getState(): ContinuousVoiceState {
    return this.state;
  }

  public setRequireWakeWord(required: boolean): void {
    this.requireWakeWord = required;
  }

  private setState(next: ContinuousVoiceState): void {
    if (this.state === next) return;
    this.state = next;
    this.callbacks.onStateChange(next);
  }

  public async start(requireWakeWord = false): Promise<{ ok: boolean; error?: string }> {
    this.requireWakeWord = requireWakeWord;
    if (this.active && this.stream) {
      if (this.audioCtx?.state === "suspended") {
        await this.audioCtx.resume().catch(() => {});
      }
      this.setState("armed");
      return { ok: true };
    }
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      const msg = "Hands-free microphone requires HTTPS (:9443).";
      this.callbacks.onError(msg);
      return { ok: false, error: msg };
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
        video: false,
      });

      this.stream = stream;
      const ctx = new AudioContext();
      if (ctx.state === "suspended") {
        await ctx.resume().catch(() => {});
      }

      // CRITICAL for Android Chrome: connect AnalyserNode -> Gain(0) -> destination
      // so the Web Audio rendering thread actively pulls samples from the mic!
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      const silentSink = ctx.createGain();
      silentSink.gain.value = 0;

      src.connect(analyser);
      analyser.connect(silentSink);
      silentSink.connect(ctx.destination);

      this.audioCtx = ctx;
      this.analyser = analyser;
      this.floatBuf = new Float32Array(new ArrayBuffer(analyser.fftSize * 4));
      this.active = true;
      this.capturing = false;
      this.speechFrames = 0;
      this.noiseFloor = 0.004;
      this.setState("armed");

      this.startVadLoop();
      return { ok: true };
    } catch (err: any) {
      const msg = `Microphone permission denied or unavailable (${err?.name || err}).`;
      this.callbacks.onError(msg);
      return { ok: false, error: msg };
    }
  }

  public stop(preserveInFlight = true): void {
    this.active = false;
    if (this.vadTimer !== null) {
      clearInterval(this.vadTimer);
      this.vadTimer = null;
    }
    if (this.recorder && this.recorder.state !== "inactive") {
      try {
        // If user was already mid-sentence when closing PiP, let it finish & transcribe instead of dropping it!
        if (!preserveInFlight) {
          this.recorder.onstop = null;
        }
        this.recorder.stop();
      } catch {
        // ignore
      }
    }
    this.recorder = null;
    if (!preserveInFlight) {
      this.chunks = [];
    }
    this.capturing = false;

    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    if (this.audioCtx) {
      void this.audioCtx.close().catch(() => {});
      this.audioCtx = null;
    }
    this.analyser = null;
    this.floatBuf = null;
    this.callbacks.onLevel?.(0);
    if (!this.inFlight) {
      this.setState("off");
    }
  }

  private computeRms(): number {
    if (!this.analyser || !this.floatBuf) return 0;
    if (this.audioCtx && this.audioCtx.state === "suspended") {
      void this.audioCtx.resume().catch(() => {});
    }
    this.analyser.getFloatTimeDomainData(this.floatBuf);
    let sum = 0;
    for (let i = 0; i < this.floatBuf.length; i++) {
      const v = this.floatBuf[i];
      sum += v * v;
    }
    return Math.sqrt(sum / this.floatBuf.length);
  }

  private startVadLoop(): void {
    if (this.vadTimer !== null) clearInterval(this.vadTimer);
    this.vadTimer = window.setInterval(() => {
      if (!this.active || !this.stream) return;

      const now = Date.now();
      // Pause VAD while HAL is speaking (+ 700ms room echo tail)
      if (this.callbacks.isHalSpeaking()) {
        this.lastHalSpokeAt = now;
        if (this.capturing) this.cancelCapture();
        return;
      }
      if (now - this.lastHalSpokeAt < 700 || this.inFlight) {
        return;
      }

      const rms = this.computeRms();
      if (now - this.lastLevelEmit > 150) {
        this.lastLevelEmit = now;
        this.callbacks.onLevel?.(Math.min(100, Math.round(rms * 900)));
      }

      // Sensitive Android-AEC-friendly threshold (0.009 min, adapts smoothly above room noise)
      const threshold = Math.max(0.009, Math.min(0.06, this.noiseFloor * 2.2));

      if (!this.capturing) {
        if (rms < threshold) {
          this.noiseFloor = this.noiseFloor * 0.95 + rms * 0.05;
          this.speechFrames = Math.max(0, this.speechFrames - 1);
        } else {
          this.speechFrames += 1;
          if (this.speechFrames >= 2) {
            this.beginCapture(now);
          }
        }
      } else {
        if (rms >= threshold * 0.65) {
          this.lastVoiceAt = now;
        }
        const elapsed = now - this.captureStartedAt;
        const silenceMs = now - this.lastVoiceAt;
        if (silenceMs >= 1050 || elapsed >= 14000) {
          this.finishCapture();
        }
      }
    }, 45);
  }

  private beginCapture(now: number): void {
    if (!this.stream || typeof MediaRecorder === "undefined") {
      this.callbacks.onError("MediaRecorder is unavailable in this browser.");
      return;
    }
    try {
      this.chunks = [];
      let rec: MediaRecorder;
      try {
        rec = this.mime.mimeType ? new MediaRecorder(this.stream, { mimeType: this.mime.mimeType }) : new MediaRecorder(this.stream);
      } catch {
        // Retry without explicit mimeType if browser rejected codec hint
        rec = new MediaRecorder(this.stream);
      }
      this.recorder = rec;
      this.capturing = true;
      this.captureStartedAt = now;
      this.lastVoiceAt = now;
      this.speechFrames = 0;

      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) this.chunks.push(ev.data);
      };
      rec.onstop = () => {
        const mimeType = rec.mimeType || this.mime.mimeType || "audio/webm";
        const blob = new Blob(this.chunks, { type: mimeType });
        this.chunks = [];
        void this.transcribeClip(blob, mimeType);
      };
      rec.start(250);
      this.setState("capturing");
    } catch (err: any) {
      this.capturing = false;
      this.callbacks.onError(`Unable to start voice recorder: ${err?.message || err}`);
    }
  }

  private cancelCapture(): void {
    this.capturing = false;
    this.speechFrames = 0;
    if (this.recorder && this.recorder.state !== "inactive") {
      try {
        this.recorder.onstop = null;
        this.recorder.stop();
      } catch {
        // ignore
      }
    }
    this.recorder = null;
    this.chunks = [];
    if (this.active) this.setState("armed");
  }

  private finishCapture(): void {
    this.capturing = false;
    this.speechFrames = 0;
    const dur = Date.now() - this.captureStartedAt;
    if (!this.recorder || this.recorder.state === "inactive") {
      if (this.active) this.setState("armed");
      return;
    }
    if (dur < 350) {
      this.cancelCapture();
      return;
    }
    this.setState("transcribing");
    try {
      this.recorder.stop();
    } catch {
      if (this.active) this.setState("armed");
    }
  }

  private async transcribeClip(blob: Blob, mimeType: string): Promise<void> {
    if (blob.size < 400) {
      if (this.active) this.setState("armed");
      return;
    }
    this.inFlight = true;
    try {
      const ext = mimeType.includes("mp4") ? "mp4" : mimeType.includes("ogg") ? "ogg" : "webm";
      const form = new FormData();
      form.append("file", blob, `utterance.${ext}`);
      form.append("transcribe_only", "true");
      const resp = await fetch("/api/voice/transcribe", { method: "POST", body: form });
      if (!resp.ok) {
        this.callbacks.onError(`Voice transcription HTTP ${resp.status}`);
        return;
      }
      const data = await resp.json();
      const text = String(data?.transcript || "").trim();
      if (text) {
        if (this.requireWakeWord) {
          const low = text.toLowerCase();
          if (/\bhal\b/.test(low) || low.includes("hey hal") || low.includes("hello hal")) {
            this.callbacks.onTranscript(text);
          }
        } else {
          this.callbacks.onTranscript(text);
        }
      }
    } catch (err: any) {
      this.callbacks.onError(`Voice upload failed: ${err?.message || err}`);
    } finally {
      this.inFlight = false;
      this.setState(this.active ? "armed" : "off");
    }
  }
}
