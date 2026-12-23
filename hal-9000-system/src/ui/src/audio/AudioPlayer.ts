/**
 * Web Audio playback queue with real-time AnalyserNode RMS extraction
 * so HAL's fisheye optical pinpoint pulses precisely in sync with Piper speech.
 */

export class HALAudioPlayer {
  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private timeData: Uint8Array<ArrayBuffer> | null = null;
  private activeSource: AudioBufferSourceNode | null = null;
  private queue: string[] = [];
  private playing = false;

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 256;
      this.timeData = new Uint8Array(new ArrayBuffer(this.analyser.fftSize));
      this.analyser.connect(this.ctx.destination);
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  public isPlaying(): boolean {
    return this.playing || this.queue.length > 0;
  }

  public unlock(): void {
    this.ensureContext();
  }

  public enqueueBase64Wav(b64: string): void {
    this.queue.push(b64);
    if (!this.playing) {
      void this.drain();
    }
  }

  public stopAll(): void {
    this.queue = [];
    if (this.activeSource) {
      try {
        this.activeSource.stop();
      } catch {
        // already stopped
      }
      this.activeSource = null;
    }
    this.playing = false;
  }

  public getCurrentRms(): number {
    if (!this.playing || !this.analyser || !this.timeData) return 0;
    this.analyser.getByteTimeDomainData(this.timeData);
    let sumSq = 0;
    for (let i = 0; i < this.timeData.length; i++) {
      const norm = (this.timeData[i] - 128) / 128;
      sumSq += norm * norm;
    }
    return Math.min(1, Math.sqrt(sumSq / this.timeData.length) * 3.0);
  }

  private async drain(): Promise<void> {
    this.playing = true;
    while (this.queue.length > 0) {
      const b64 = this.queue.shift();
      if (!b64) continue;
      try {
        await this.playOne(b64);
      } catch {
        // Ignore browser autoplay rejection prior to first click
      }
    }
    this.playing = false;
  }

  private async playOne(b64: string): Promise<void> {
    const ctx = this.ensureContext();
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const audioBuf = await ctx.decodeAudioData(bytes.buffer.slice(0));

    await new Promise<void>((resolve) => {
      const src = ctx.createBufferSource();
      src.buffer = audioBuf;
      if (this.analyser) {
        src.connect(this.analyser);
      } else {
        src.connect(ctx.destination);
      }
      this.activeSource = src;
      src.onended = () => {
        if (this.activeSource === src) this.activeSource = null;
        resolve();
      };
      src.start();
    });
  }
}
