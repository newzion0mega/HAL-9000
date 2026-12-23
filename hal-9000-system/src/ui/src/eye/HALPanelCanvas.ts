/**
 * Authentic 2001: A Space Odyssey Vertical Rectangular HAL 9000 Wall Panel Renderer.
 *
 * Proportions: 300 x 620 (1 : 2.06 portrait ratio — faithful to Kubrick's Discovery One
 * brushed-aluminum faceplate AND within Android/iOS Picture-in-Picture legal aspect bounds).
 *
 * Renders:
 *  - Brushed aluminum outer machined frame
 *  - Glossy black upper faceplate with split-box blue/black HAL | 9000 nameplate
 *  - Recessed Fisheye Nikkor 8mm f/8 audio-reactive crimson/amber lens + specular reflections
 *  - Perforated brushed-aluminum lower speaker grille + live PTT/status indicator strip
 *
 * Drives BOTH the Fullscreen Movie Mode AND the PiP Video Stream (canvas.captureStream(30)).
 */

import type { EyeState } from "./FisheyeCanvas";

export class HALPanelCanvas {
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D;
  private rmsProvider: () => number;
  private state: EyeState = "idle";
  private watching = false;
  private screenSharing = false;
  private listening = false;
  private handsFreeArmed = false;
  private transcribing = false;
  private regressionFactor = 0;
  private smoothRms = 0;
  private timerId: number | null = null;
  private grilleCache: HTMLCanvasElement | null = null;

  public static readonly LOGICAL_W = 300;
  public static readonly LOGICAL_H = 620;

  constructor(canvas: HTMLCanvasElement, rmsProvider: () => number) {
    this.canvas = canvas;
    this.canvas.width = HALPanelCanvas.LOGICAL_W;
    this.canvas.height = HALPanelCanvas.LOGICAL_H;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("Unable to acquire 2D context for HALPanelCanvas");
    }
    this.ctx = ctx;
    this.rmsProvider = rmsProvider;
    this.buildGrilleCache();
    this.start();
  }

  public setState(
    state: EyeState,
    opts?: { watching?: boolean; screenSharing?: boolean; listening?: boolean; regressionFactor?: number }
  ): void {
    this.state = state;
    if (opts) {
      if (typeof opts.watching === "boolean") this.watching = opts.watching;
      if (typeof opts.screenSharing === "boolean") this.screenSharing = opts.screenSharing;
      if (typeof opts.listening === "boolean") this.listening = opts.listening;
      if (typeof opts.regressionFactor === "number") this.regressionFactor = opts.regressionFactor;
    }
  }

  public setListening(listening: boolean): void {
    this.listening = listening;
  }

  public setHandsFreeStatus(armed: boolean, transcribing = false): void {
    this.handsFreeArmed = armed;
    this.transcribing = transcribing;
  }

  public setIndicators(watching: boolean, screenSharing: boolean): void {
    this.watching = watching;
    this.screenSharing = screenSharing;
  }

  public getCanvas(): HTMLCanvasElement {
    return this.canvas;
  }

  private buildGrilleCache(): void {
    const w = 264;
    const h = 152;
    const off = document.createElement("canvas");
    off.width = w;
    off.height = h;
    const c = off.getContext("2d");
    if (!c) return;

    // Brushed aluminum speaker grille base
    const grad = c.createLinearGradient(0, 0, w, h);
    grad.addColorStop(0.0, "#b8bec6");
    grad.addColorStop(0.35, "#8b929b");
    grad.addColorStop(0.65, "#676e78");
    grad.addColorStop(1.0, "#9ea6b0");
    c.fillStyle = grad;
    c.fillRect(0, 0, w, h);

    // Subtle horizontal brushed-metal grain lines
    c.fillStyle = "rgba(255,255,255,0.06)";
    for (let y = 0; y < h; y += 2) {
      c.fillRect(0, y, w, 1);
    }

    // Iconic perforated acoustic dot matrix
    c.fillStyle = "#17191e";
    const stepX = 11;
    const stepY = 10;
    for (let y = 12; y < h - 10; y += stepY) {
      const offset = ((y / stepY) | 0) % 2 === 0 ? 0 : stepX / 2;
      for (let x = 12 + offset; x < w - 10; x += stepX) {
        c.beginPath();
        c.arc(x, y, 2.3, 0, Math.PI * 2);
        c.fill();
      }
    }

    // Inner recessed grille border
    c.strokeStyle = "rgba(0,0,0,0.55)";
    c.lineWidth = 2;
    c.strokeRect(1, 1, w - 2, h - 2);
    this.grilleCache = off;
  }

  private start(): void {
    // Use a lightweight 15 FPS timer instead of 60 FPS rAF so PiP keeps getting
    // steady frames even when Android Chrome is minimized, at ~75% lower GPU/CPU load!
    if (this.timerId !== null) clearInterval(this.timerId);
    this.renderFrame(performance.now() / 1000);
    this.timerId = window.setInterval(() => {
      const targetRms = this.rmsProvider();
      this.smoothRms += (targetRms - this.smoothRms) * 0.35;
      this.renderFrame(performance.now() / 1000);
    }, 66);
  }

  public destroy(): void {
    if (this.timerId !== null) {
      clearInterval(this.timerId);
      this.timerId = null;
    }
  }

  private renderFrame(t: number): void {
    const ctx = this.ctx;
    const W = HALPanelCanvas.LOGICAL_W;
    const H = HALPanelCanvas.LOGICAL_H;

    // 1. Brushed aluminum machined outer chassis
    const frameGrad = ctx.createLinearGradient(0, 0, W, H);
    frameGrad.addColorStop(0.0, "#d4d9e0");
    frameGrad.addColorStop(0.25, "#878f9a");
    frameGrad.addColorStop(0.55, "#4e555f");
    frameGrad.addColorStop(0.82, "#a8b0ba");
    frameGrad.addColorStop(1.0, "#666e78");
    ctx.fillStyle = frameGrad;
    ctx.fillRect(0, 0, W, H);

    // Dark recessed inner bezel
    ctx.fillStyle = "#14161b";
    ctx.fillRect(10, 10, W - 20, H - 20);

    // 2. Glossy jet-black main upper panel (top + lens housing)
    const upperX = 18;
    const upperY = 18;
    const upperW = W - 36;
    const upperH = 420;
    const blackGrad = ctx.createLinearGradient(upperX, upperY, upperX + upperW, upperY + upperH);
    blackGrad.addColorStop(0, "#121419");
    blackGrad.addColorStop(0.45, "#06070a");
    blackGrad.addColorStop(1, "#0b0d12");
    ctx.fillStyle = blackGrad;
    ctx.fillRect(upperX, upperY, upperW, upperH);

    // Subtle glass sheen across upper acrylic faceplate
    ctx.save();
    ctx.beginPath();
    ctx.rect(upperX, upperY, upperW, upperH);
    ctx.clip();
    const sheen = ctx.createLinearGradient(upperX, upperY, upperX + upperW * 0.7, upperY + 180);
    sheen.addColorStop(0, "rgba(255,255,255,0.08)");
    sheen.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = sheen;
    ctx.beginPath();
    ctx.moveTo(upperX, upperY);
    ctx.lineTo(upperX + upperW, upperY);
    ctx.lineTo(upperX + upperW, upperY + 95);
    ctx.lineTo(upperX, upperY + 155);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    // 3. Canonical Split-Box "HAL | 9000" Nameplate at top center
    const badgeW = 148;
    const badgeH = 28;
    const badgeX = (W - badgeW) / 2;
    const badgeY = 44;

    ctx.fillStyle = "#1e5aa8"; // HAL Blue
    ctx.fillRect(badgeX, badgeY, badgeW / 2, badgeH);
    ctx.fillStyle = "#08090c"; // Deep Black
    ctx.fillRect(badgeX + badgeW / 2, badgeY, badgeW / 2, badgeH);
    ctx.strokeStyle = "#d5dbe3";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(badgeX, badgeY, badgeW, badgeH);

    ctx.fillStyle = "#ffffff";
    ctx.font = 'bold 14px "Michroma", "Orbitron", sans-serif';
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("H A L", badgeX + badgeW * 0.25, badgeY + badgeH / 2 + 1);
    ctx.fillText("9000", badgeX + badgeW * 0.75, badgeY + badgeH / 2 + 1);

    // 4. Recessed Fisheye Nikkor 8mm f/8 Optical Lens in center
    const cx = W / 2;
    const cy = 266;
    const outerR = 104;

    // Outer metallic lens barrel
    const barrelGrad = ctx.createLinearGradient(cx - outerR, cy - outerR, cx + outerR, cy + outerR);
    barrelGrad.addColorStop(0.0, "#e1e5eb");
    barrelGrad.addColorStop(0.32, "#7e8691");
    barrelGrad.addColorStop(0.62, "#323841");
    barrelGrad.addColorStop(0.86, "#aab2bc");
    barrelGrad.addColorStop(1.0, "#555d68");
    ctx.beginPath();
    ctx.arc(cx, cy, outerR, 0, Math.PI * 2);
    ctx.fillStyle = barrelGrad;
    ctx.fill();

    // Dark recessed lens rim
    const innerRingR = outerR * 0.88;
    ctx.beginPath();
    ctx.arc(cx, cy, innerRingR, 0, Math.PI * 2);
    ctx.fillStyle = "#060609";
    ctx.fill();

    // Luminance modulation from state + live audio RMS
    let intensity = 0.64 + 0.08 * Math.sin(t * 1.15);
    if (this.state === "speaking" || this.smoothRms > 0.02) {
      intensity = Math.min(1.28, 0.74 + this.smoothRms * 1.4);
    } else if (this.listening || this.state === "listening") {
      intensity = 0.85 + 0.14 * Math.sin(t * 5.5);
    } else if (this.state === "thinking") {
      intensity = 0.7 + 0.18 * Math.sin(t * 3.1);
    } else if (this.state === "degraded") {
      intensity = 0.36 + 0.1 * Math.sin(t * 2.0);
    } else if (this.state === "regression") {
      const flicker = Math.sin(t * 17) > 0.7 ? 0.76 : 1.0;
      intensity = Math.max(0.14, (0.7 - 0.55 * this.regressionFactor) * flicker);
    }

    const lensR = outerR * 0.81;
    const glowR = lensR * (0.87 + Math.min(0.18, this.smoothRms * 0.25));
    const eyeGrad = ctx.createRadialGradient(cx, cy, lensR * 0.03, cx, cy, glowR);
    if (this.state === "degraded") {
      eyeGrad.addColorStop(0.0, `rgba(255, 224, 130, ${Math.min(1, intensity)})`);
      eyeGrad.addColorStop(0.24, `rgba(214, 118, 22, ${Math.min(1, intensity * 0.9)})`);
      eyeGrad.addColorStop(0.68, `rgba(92, 18, 12, ${Math.min(1, intensity * 0.8)})`);
      eyeGrad.addColorStop(1.0, "rgba(6, 6, 9, 1)");
    } else {
      eyeGrad.addColorStop(0.0, `rgba(255, 250, 202, ${Math.min(1, intensity)})`);
      eyeGrad.addColorStop(0.14, `rgba(255, 214, 70, ${Math.min(1, intensity)})`);
      eyeGrad.addColorStop(0.3, `rgba(255, 58, 26, ${Math.min(1, intensity * 0.95)})`);
      eyeGrad.addColorStop(0.6, `rgba(182, 10, 18, ${Math.min(1, intensity * 0.85)})`);
      eyeGrad.addColorStop(0.86, `rgba(68, 0, 5, ${Math.min(1, intensity * 0.75)})`);
      eyeGrad.addColorStop(1.0, "rgba(5, 5, 8, 1)");
    }

    ctx.beginPath();
    ctx.arc(cx, cy, lensR, 0, Math.PI * 2);
    ctx.fillStyle = eyeGrad;
    ctx.fill();

    // Central luminous yellow-orange pinpoint
    const pinR = lensR * (0.085 + this.smoothRms * 0.075);
    const pinGrad = ctx.createRadialGradient(cx, cy, 0, cx, cy, pinR * 2.0);
    pinGrad.addColorStop(0.0, `rgba(255, 255, 232, ${Math.min(1, intensity + 0.15)})`);
    pinGrad.addColorStop(0.5, `rgba(255, 200, 48, ${Math.min(0.95, intensity)})`);
    pinGrad.addColorStop(1.0, "rgba(255, 60, 20, 0)");
    ctx.beginPath();
    ctx.arc(cx, cy, pinR * 2.0, 0, Math.PI * 2);
    ctx.fillStyle = pinGrad;
    ctx.fill();

    // Curved fisheye specular reflections
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, lensR * 0.96, 0, Math.PI * 2);
    ctx.clip();
    ctx.strokeStyle = "rgba(255, 255, 255, 0.25)";
    ctx.lineWidth = 5;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.arc(cx, cy, lensR * 0.68, -Math.PI * 0.76, -Math.PI * 0.36);
    ctx.stroke();
    ctx.strokeStyle = "rgba(255, 255, 255, 0.13)";
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.arc(cx, cy, lensR * 0.54, -Math.PI * 0.72, -Math.PI * 0.42);
    ctx.stroke();
    ctx.restore();

    // Listening / Thinking / Watching / Screen Sharing bezel indicators
    if (this.listening || this.state === "listening") {
      ctx.strokeStyle = `rgba(120, 230, 255, ${0.55 + 0.35 * Math.sin(t * 6.5)})`;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(cx, cy, innerRingR * 0.96, 0, Math.PI * 2);
      ctx.stroke();
    } else if (this.state === "thinking") {
      ctx.strokeStyle = "rgba(255, 216, 77, 0.75)";
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(cx, cy, innerRingR * 0.96, t * 2.4, t * 2.4 + Math.PI * 0.65);
      ctx.stroke();
    }
    if (this.watching) {
      ctx.strokeStyle = "#47e38c";
      ctx.lineWidth = 3.5;
      ctx.beginPath();
      ctx.arc(cx, cy, outerR * 0.97, -Math.PI * 0.85, -Math.PI * 0.15);
      ctx.stroke();
    }
    if (this.screenSharing) {
      ctx.strokeStyle = "#6be5ff";
      ctx.lineWidth = 3.5;
      ctx.beginPath();
      ctx.arc(cx, cy, outerR * 0.97, Math.PI * 0.15, Math.PI * 0.85);
      ctx.stroke();
    }

    // Horizontal aluminum divider bar between lens and speaker grille
    ctx.fillStyle = "#8a929c";
    ctx.fillRect(18, 438, W - 36, 6);

    // 5. Perforated brushed-aluminum lower speaker grille
    if (this.grilleCache) {
      ctx.drawImage(this.grilleCache, 18, 448, W - 36, 152);
    }

    // 6. Crisp live status / hands-free mic bar at bottom of speaker grille
    const statusText = this.listening
      ? "● LISTENING — SPEAK NOW"
      : this.transcribing
        ? "TRANSCRIBING SPEECH..."
        : this.state === "speaking" || this.smoothRms > 0.03
          ? "HAL 9000 · SPEAKING"
          : this.state === "thinking"
            ? "PROCESSING..."
            : this.handsFreeArmed
              ? "● MIC LIVE — SPEAK TO HAL"
              : "TAP HAL OR PTT TO SPEAK";

    const barFill = this.listening
      ? "rgba(185, 18, 24, 0.94)"
      : this.handsFreeArmed
        ? "rgba(16, 78, 50, 0.90)"
        : "rgba(8, 10, 14, 0.84)";
    const barStroke = this.listening
      ? "#ffd84d"
      : this.handsFreeArmed
        ? "#47e38c"
        : "rgba(255,255,255,0.28)";

    ctx.fillStyle = barFill;
    ctx.fillRect(22, 564, W - 44, 26);
    ctx.strokeStyle = barStroke;
    ctx.lineWidth = 1.2;
    ctx.strokeRect(22, 564, W - 44, 26);

    ctx.fillStyle = "#ffffff";
    ctx.font = '11px "Share Tech Mono", monospace';
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(statusText, W / 2, 577);
  }
}
