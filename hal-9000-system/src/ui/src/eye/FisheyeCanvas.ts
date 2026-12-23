/**
 * Concentric Crimson/Amber Optical Fisheye Eye (Nikkor 8mm f/8 inspired)
 * Driven in real time by Web Audio AnalyserNode RMS amplitude and HAL state.
 */

export type EyeState = "idle" | "listening" | "thinking" | "speaking" | "alert" | "degraded" | "regression";

export class FisheyeCanvas {
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D;
  private state: EyeState = "idle";
  private watching = false;
  private screenSharing = false;
  private regressionFactor = 0;
  private rmsProvider: () => number;
  private smoothRms = 0;
  private rafId = 0;
  private paused = false;

  constructor(canvas: HTMLCanvasElement, rmsProvider: () => number) {
    this.canvas = canvas;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("Unable to acquire 2D canvas context for HAL fisheye eye");
    }
    this.ctx = ctx;
    this.rmsProvider = rmsProvider;
    this.resize();
    this.start();
  }

  public setState(state: EyeState, watching?: boolean, regressionFactor?: number): void {
    this.state = state;
    if (typeof watching === "boolean") this.watching = watching;
    if (typeof regressionFactor === "number") this.regressionFactor = regressionFactor;
  }

  public setWatching(watching: boolean): void {
    this.watching = watching;
  }

  public setScreenSharing(sharing: boolean): void {
    this.screenSharing = sharing;
  }

  private resize(): void {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = this.canvas.getBoundingClientRect();
    const size = Math.max(180, Math.round(rect.width || 196));
    this.canvas.width = Math.round(size * dpr);
    this.canvas.height = Math.round(size * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  public setPaused(paused: boolean): void {
    this.paused = paused;
  }

  private start(): void {
    const draw = (nowMs: number) => {
      if (!this.paused) {
        const targetRms = this.rmsProvider();
        this.smoothRms += (targetRms - this.smoothRms) * 0.28;
        this.renderFrame(nowMs / 1000);
      }
      this.rafId = requestAnimationFrame(draw);
    };
    this.rafId = requestAnimationFrame(draw);
  }

  public destroy(): void {
    cancelAnimationFrame(this.rafId);
  }

  private renderFrame(t: number): void {
    const ctx = this.ctx;
    const size = this.canvas.width / Math.min(window.devicePixelRatio || 1, 2);
    const cx = size / 2;
    const cy = size / 2;
    const outerR = size * 0.47;

    ctx.clearRect(0, 0, size, size);

    // 1. Brushed aluminum metallic bezel
    const bezelGrad = ctx.createLinearGradient(cx - outerR, cy - outerR, cx + outerR, cy + outerR);
    bezelGrad.addColorStop(0.0, "#d7dce2");
    bezelGrad.addColorStop(0.32, "#7c848f");
    bezelGrad.addColorStop(0.62, "#3a4049");
    bezelGrad.addColorStop(0.85, "#a6aeb8");
    bezelGrad.addColorStop(1.0, "#5a626d");

    ctx.beginPath();
    ctx.arc(cx, cy, outerR, 0, Math.PI * 2);
    ctx.fillStyle = bezelGrad;
    ctx.fill();

    // Inner bevel chamfer
    const innerRingR = outerR * 0.87;
    ctx.beginPath();
    ctx.arc(cx, cy, innerRingR, 0, Math.PI * 2);
    ctx.fillStyle = "#08080b";
    ctx.fill();

    // 2. Compute luminance modulation from state + audio RMS
    let intensity = 0.62 + 0.08 * Math.sin(t * 1.15); // calm 0.18 Hz breathing
    if (this.state === "speaking" || this.smoothRms > 0.02) {
      intensity = Math.min(1.25, 0.72 + this.smoothRms * 1.35);
    } else if (this.state === "listening") {
      intensity = 0.82 + 0.14 * Math.sin(t * 5.2);
    } else if (this.state === "thinking") {
      intensity = 0.68 + 0.18 * Math.sin(t * 3.1);
    } else if (this.state === "degraded") {
      intensity = 0.35 + 0.1 * Math.sin(t * 2.0);
    } else if (this.state === "regression") {
      const flicker = Math.sin(t * 17) > 0.7 ? 0.78 : 1.0;
      intensity = Math.max(0.14, (0.7 - 0.55 * this.regressionFactor) * flicker);
    }

    // 3. Concentric deep crimson -> bright scarlet -> yellow-orange pinpoint
    const lensR = outerR * 0.80;
    const glowR = lensR * (0.86 + Math.min(0.18, this.smoothRms * 0.25));
    const eyeGrad = ctx.createRadialGradient(cx, cy, lensR * 0.03, cx, cy, glowR);

    if (this.state === "degraded") {
      eyeGrad.addColorStop(0.0, `rgba(255, 224, 130, ${Math.min(1, intensity)})`);
      eyeGrad.addColorStop(0.22, `rgba(214, 118, 22, ${Math.min(1, intensity * 0.9)})`);
      eyeGrad.addColorStop(0.65, `rgba(92, 18, 12, ${Math.min(1, intensity * 0.8)})`);
      eyeGrad.addColorStop(1.0, "rgba(8, 8, 11, 1)");
    } else {
      eyeGrad.addColorStop(0.0, `rgba(255, 249, 198, ${Math.min(1, intensity)})`);
      eyeGrad.addColorStop(0.13, `rgba(255, 214, 70, ${Math.min(1, intensity)})`);
      eyeGrad.addColorStop(0.28, `rgba(255, 58, 26, ${Math.min(1, intensity * 0.95)})`);
      eyeGrad.addColorStop(0.58, `rgba(182, 10, 18, ${Math.min(1, intensity * 0.85)})`);
      eyeGrad.addColorStop(0.84, `rgba(68, 0, 5, ${Math.min(1, intensity * 0.75)})`);
      eyeGrad.addColorStop(1.0, "rgba(6, 6, 9, 1)");
    }

    ctx.beginPath();
    ctx.arc(cx, cy, lensR, 0, Math.PI * 2);
    ctx.fillStyle = eyeGrad;
    ctx.fill();

    // Central luminous pinpoint expanding slightly on speech peaks
    const pinR = lensR * (0.085 + this.smoothRms * 0.07);
    const pinGrad = ctx.createRadialGradient(cx, cy, 0, cx, cy, pinR * 1.9);
    pinGrad.addColorStop(0.0, `rgba(255, 255, 230, ${Math.min(1, intensity + 0.15)})`);
    pinGrad.addColorStop(0.5, `rgba(255, 200, 48, ${Math.min(0.95, intensity)})`);
    pinGrad.addColorStop(1.0, "rgba(255, 60, 20, 0)");
    ctx.beginPath();
    ctx.arc(cx, cy, pinR * 1.9, 0, Math.PI * 2);
    ctx.fillStyle = pinGrad;
    ctx.fill();

    // 4. Fisheye Nikkor 8mm f/8 specular glass reflections
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, lensR * 0.96, 0, Math.PI * 2);
    ctx.clip();

    ctx.strokeStyle = "rgba(255, 255, 255, 0.24)";
    ctx.lineWidth = 4.5;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.arc(cx, cy, lensR * 0.68, -Math.PI * 0.76, -Math.PI * 0.36);
    ctx.stroke();

    ctx.strokeStyle = "rgba(255, 255, 255, 0.12)";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.arc(cx, cy, lensR * 0.54, -Math.PI * 0.72, -Math.PI * 0.42);
    ctx.stroke();

    ctx.strokeStyle = "rgba(255, 190, 190, 0.10)";
    ctx.lineWidth = 2.0;
    ctx.beginPath();
    ctx.arc(cx, cy, lensR * 0.72, Math.PI * 0.18, Math.PI * 0.44);
    ctx.stroke();
    ctx.restore();

    // 5. Listening / Thinking subtle aperture ring
    if (this.state === "listening") {
      ctx.strokeStyle = `rgba(180, 235, 255, ${0.45 + 0.35 * Math.sin(t * 6)})`;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(cx, cy, innerRingR * 0.96, 0, Math.PI * 2);
      ctx.stroke();
    } else if (this.state === "thinking") {
      ctx.strokeStyle = "rgba(255, 216, 77, 0.65)";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(cx, cy, innerRingR * 0.96, t * 2.4, t * 2.4 + Math.PI * 0.65);
      ctx.stroke();
    }

    // 6. Privacy-First Optical Sensor ("WATCHING") & Client Screen Share bezel indicators
    if (this.watching) {
      ctx.strokeStyle = "#47e38c";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(cx, cy, outerR * 0.97, -Math.PI * 0.85, -Math.PI * 0.15);
      ctx.stroke();
    }
    if (this.screenSharing) {
      ctx.strokeStyle = "#6be5ff";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(cx, cy, outerR * 0.97, Math.PI * 0.15, Math.PI * 0.85);
      ctx.stroke();
    }
  }
}
