/** S5 语音输入采集：16kHz 单声道 PCM16 → WAV。
 * 优先使用 AudioWorklet（现代浏览器），回退到已废弃的 ScriptProcessorNode（旧引擎）。
 * 音频只在内存累积，识别完即丢；不缓存、不上云、不落盘。 */

const SAMPLE_RATE = 16000;
const LEGACY_FRAME = 4096;
export const MAX_RECORD_SECONDS = 60;

// ─── 对外 API ───────────────────────────────────────────────────────────────

export class MicRecorder {
  private impl: WorkletRecorder | LegacyRecorder | null = null;
  private peak = 0;
  private deviceLabel = "";

  async start(onLevel: (rms: number) => void, onAutoStop: () => void): Promise<void> {
    this.peak = 0;
    this.deviceLabel = "";
    const wrappedLevel = (rms: number) => {
      if (rms > this.peak) this.peak = rms;
      onLevel(rms);
    };
    // 优先尝试 AudioWorklet
    if (typeof AudioWorklet !== "undefined") {
      const rec = new WorkletRecorder();
      try {
        await rec.start(wrappedLevel, onAutoStop);
        this.deviceLabel = rec.deviceLabel;
        this.impl = rec;
        return;
      } catch {
        // AudioWorklet 失败（如文件加载 404）→ 回退
        rec.cancel();
      }
    }
    // 回退：ScriptProcessorNode
    const legacy = new LegacyRecorder();
    await legacy.start(wrappedLevel, onAutoStop);
    this.deviceLabel = legacy.deviceLabel;
    this.impl = legacy;
  }

  /** 停止采集并返回 WAV；调用后音频缓冲即清空。 */
  stop(): Blob {
    if (!this.impl) return pcmToWav(new Int16Array(0));
    const blob = this.impl.stop();
    this.impl = null;
    return blob;
  }

  /** 返回本次录制期间的最大音量峰值与实际采集设备名，用于诊断 Chrome 选错静音麦克风。 */
  stats(): { peakRms: number; deviceLabel: string } {
    return { peakRms: this.peak, deviceLabel: this.deviceLabel };
  }

  cancel(): void {
    this.impl?.cancel();
    this.impl = null;
  }
}

// ─── AudioWorklet 实现 ──────────────────────────────────────────────────────

class WorkletRecorder {
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private node: AudioWorkletNode | null = null;
  private sink: GainNode | null = null;
  private chunks: Int16Array[] = [];
  private autoStop: ReturnType<typeof setTimeout> | null = null;
  deviceLabel = "";

  async start(onLevel: (rms: number) => void, onAutoStop: () => void): Promise<void> {
    // 跟随硬件原生采样率（避免 Chrome 在 48kHz 设备上强设 16kHz 导致全零静音），停止时由 resamplePcm 统一转 16kHz
    const ctx = new AudioContext();
    this.ctx = ctx;
    // 在用户手势同步阶段立即触发 resume，避免 Chrome 经过 await 后手势激活过期导致持续 suspended
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => { /* 忽略 */ });
    }

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.stream = stream;
    this.deviceLabel = stream.getAudioTracks()[0]?.label ?? "";

    // 加载 worklet 模块（public/ 下的绝对路径）
    await ctx.audioWorklet.addModule("/pcm-processor.js");

    if (ctx.state === "suspended") {
      try { await ctx.resume(); } catch { /* 部分环境拒绝，仍尝试采音 */ }
    }

    const src = ctx.createMediaStreamSource(stream);
    const node = new AudioWorkletNode(ctx, "pcm-processor");
    const sink = ctx.createGain();
    sink.gain.value = 0;
    this.node = node;
    this.sink = sink;
    this.chunks = [];

    node.port.onmessage = (ev: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) => {
      this.chunks.push(new Int16Array(ev.data.pcm));
      onLevel(ev.data.rms);
    };

    src.connect(node);
    // 通过零增益节点连到 destination，确保 Chrome 稳定驱动 worklet 帧回调且零回声外泄
    node.connect(sink);
    sink.connect(ctx.destination);

    this.autoStop = setTimeout(onAutoStop, MAX_RECORD_SECONDS * 1000);
  }

  stop(): Blob {
    const rate = this.ctx?.sampleRate ?? SAMPLE_RATE;
    const chunks = this.chunks;
    this.release();
    return assembleWav(chunks, rate);
  }

  cancel(): void {
    this.release();
  }

  private release(): void {
    if (this.autoStop !== null) { clearTimeout(this.autoStop); this.autoStop = null; }
    try { this.node?.disconnect(); } catch { /* already disconnected */ }
    try { this.sink?.disconnect(); } catch { /* already disconnected */ }
    this.node = null;
    this.sink = null;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    if (this.ctx) { void this.ctx.close(); this.ctx = null; }
    this.chunks = [];
  }
}

// ─── ScriptProcessorNode 回退实现 ───────────────────────────────────────────

class LegacyRecorder {
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private proc: ScriptProcessorNode | null = null;
  private sink: GainNode | null = null;
  private chunks: Int16Array[] = [];
  private autoStop: ReturnType<typeof setTimeout> | null = null;
  deviceLabel = "";

  async start(onLevel: (rms: number) => void, onAutoStop: () => void): Promise<void> {
    const ctx = new AudioContext();
    this.ctx = ctx;
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => { /* 忽略 */ });
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      this.stream = stream;
      this.deviceLabel = stream.getAudioTracks()[0]?.label ?? "";
      if (ctx.state === "suspended") {
        try { await ctx.resume(); } catch { /* 部分环境拒绝，仍尝试采音 */ }
      }
      const src = ctx.createMediaStreamSource(stream);
      const proc = ctx.createScriptProcessor(LEGACY_FRAME, 1, 1);
      this.proc = proc;
      const sink = ctx.createGain();
      sink.gain.value = 0;
      this.sink = sink;
      this.chunks = [];

      proc.onaudioprocess = (ev: AudioProcessingEvent) => {
        const input = ev.inputBuffer.getChannelData(0);
        const pcm = new Int16Array(input.length);
        let sum = 0;
        for (let i = 0; i < input.length; i++) {
          const v = Math.max(-1, Math.min(1, input[i] ?? 0));
          pcm[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
          sum += v * v;
        }
        this.chunks.push(pcm);
        onLevel(Math.sqrt(sum / input.length));
      };

      src.connect(proc);
      proc.connect(sink);
      sink.connect(ctx.destination);
      this.autoStop = setTimeout(onAutoStop, MAX_RECORD_SECONDS * 1000);
    } catch (e) {
      this.release();
      throw e;
    }
  }

  stop(): Blob {
    const rate = this.ctx?.sampleRate ?? SAMPLE_RATE;
    const chunks = this.chunks;
    this.release();
    return assembleWav(chunks, rate);
  }

  cancel(): void {
    this.release();
  }

  private release(): void {
    if (this.autoStop !== null) { clearTimeout(this.autoStop); this.autoStop = null; }
    try { this.proc?.disconnect(); } catch { /* already disconnected */ }
    try { this.sink?.disconnect(); } catch { /* already disconnected */ }
    this.proc = null;
    this.sink = null;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    if (this.ctx) { void this.ctx.close(); this.ctx = null; }
    this.chunks = [];
  }
}

// ─── 共享工具 ────────────────────────────────────────────────────────────────

function assembleWav(chunks: Int16Array[], sourceRate = SAMPLE_RATE): Blob {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const raw = new Int16Array(total);
  let off = 0;
  for (const c of chunks) { raw.set(c, off); off += c.length; }
  const pcm = sourceRate === SAMPLE_RATE ? raw : resamplePcm(raw, sourceRate, SAMPLE_RATE);
  return pcmToWav(pcm);
}

/** 设备实际采样率不是 16k 时（部分 iOS/旧浏览器）线性插值重采样，避免识别变调。 */
function resamplePcm(pcm: Int16Array, from: number, to: number): Int16Array {
  const ratio = from / to;
  const len = Math.floor(pcm.length / ratio);
  const out = new Int16Array(len);
  for (let i = 0; i < len; i++) {
    const pos = i * ratio;
    const i0 = Math.floor(pos);
    const i1 = Math.min(i0 + 1, pcm.length - 1);
    const frac = pos - i0;
    const a = pcm[i0] ?? 0;
    const b = pcm[i1] ?? 0;
    out[i] = Math.round(a + (b - a) * frac);
  }
  return out;
}

export function pcmToWav(pcm: Int16Array): Blob {
  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const v = new DataView(buf);
  const str = (off: number, s: string) => { for (let i = 0; i < s.length; i++) v.setUint8(off + i, s.charCodeAt(i)); };
  str(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE");
  str(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, SAMPLE_RATE, true); v.setUint32(28, SAMPLE_RATE * 2, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, pcm.length * 2, true);
  new Int16Array(buf, 44).set(pcm);
  return new Blob([buf], { type: "audio/wav" });
}

/** 免提连续语音监听器：单次打开麦克风，前端实时能量检测自动起录 + 静音自动断句。
 * 特性：250ms 预缓冲防止吞掉首字；支持 pause/resume 避免播报 TTS 时自激回声；音频只在内存，挂断立即释放。 */
export interface ContinuousCallbacks {
  onLevel: (rms: number) => void;
  onSpeechStart: () => void;
  onUtterance: (wav: Blob) => void;
}

const VAD_START_RMS = 0.022;
const VAD_END_SILENCE_MS = 1250;
const VAD_MIN_SPEECH_MS = 350;
const VAD_MAX_UTTERANCE_MS = 15000;
const PRE_ROLL_CHUNKS = 8;

export class ContinuousVoiceListener {
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private worklet: AudioWorkletNode | null = null;
  private proc: ScriptProcessorNode | null = null;
  private sink: GainNode | null = null;
  private paused = false;
  private speaking = false;
  private speechStartAt = 0;
  private lastVoiceAt = 0;
  private preRoll: Int16Array[] = [];
  private activeChunks: Int16Array[] = [];
  private cb: ContinuousCallbacks | null = null;

  async start(cb: ContinuousCallbacks): Promise<void> {
    this.cb = cb;
    this.paused = false;
    this.speaking = false;
    this.preRoll = [];
    this.activeChunks = [];

    const ctx = new AudioContext();
    this.ctx = ctx;
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => { /* 忽略 */ });
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      this.stream = stream;
      if (ctx.state === "suspended") {
        try { await ctx.resume(); } catch { /* 忽略 */ }
      }
      const src = ctx.createMediaStreamSource(stream);

      if (typeof AudioWorklet !== "undefined") {
        try {
          await ctx.audioWorklet.addModule("/pcm-processor.js");
          const node = new AudioWorkletNode(ctx, "pcm-processor");
          const sink = ctx.createGain();
          sink.gain.value = 0;
          this.worklet = node;
          this.sink = sink;
          node.port.onmessage = (ev: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) => {
            this.handleFrame(new Int16Array(ev.data.pcm), ev.data.rms);
          };
          src.connect(node);
          node.connect(sink);
          sink.connect(ctx.destination);
          return;
        } catch {
          try { this.worklet?.disconnect(); } catch { /* 忽略 */ }
          try { this.sink?.disconnect(); } catch { /* 忽略 */ }
          this.worklet = null;
          this.sink = null;
        }
      }

      const proc = ctx.createScriptProcessor(LEGACY_FRAME, 1, 1);
      this.proc = proc;
      const sink = ctx.createGain();
      sink.gain.value = 0;
      this.sink = sink;
      proc.onaudioprocess = (ev: AudioProcessingEvent) => {
        const input = ev.inputBuffer.getChannelData(0);
        const pcm = new Int16Array(input.length);
        let sum = 0;
        for (let i = 0; i < input.length; i++) {
          const v = Math.max(-1, Math.min(1, input[i] ?? 0));
          pcm[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
          sum += v * v;
        }
        this.handleFrame(pcm, Math.sqrt(sum / input.length));
      };
      src.connect(proc);
      proc.connect(sink);
      sink.connect(ctx.destination);
    } catch (e) {
      this.stop();
      throw e;
    }
  }

  /** 播报 TTS 或思考中暂停收音，清空残余缓冲防止自激。 */
  setPaused(p: boolean): void {
    this.paused = p;
    if (p) {
      this.speaking = false;
      this.preRoll = [];
      this.activeChunks = [];
      this.cb?.onLevel(0);
    }
  }

  /** 挂断或闭麦时同时静音硬件音轨，确保真正不收音。 */
  setMicTrackEnabled(enabled: boolean): void {
    this.stream?.getAudioTracks().forEach((t) => { t.enabled = enabled; });
  }

  /** 用户手动点「说完了」立即截断当前话语并发送。 */
  flushNow(): boolean {
    if (!this.speaking || this.activeChunks.length === 0) return false;
    this.emitUtterance();
    return true;
  }

  stop(): void {
    this.paused = true;
    this.speaking = false;
    this.preRoll = [];
    this.activeChunks = [];
    try { this.worklet?.disconnect(); } catch { /* 忽略 */ }
    try { this.proc?.disconnect(); } catch { /* 忽略 */ }
    try { this.sink?.disconnect(); } catch { /* 忽略 */ }
    this.worklet = null;
    this.proc = null;
    this.sink = null;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    if (this.ctx) { void this.ctx.close(); this.ctx = null; }
    this.cb = null;
  }

  private handleFrame(pcm: Int16Array, rms: number): void {
    if (this.paused) return;
    this.cb?.onLevel(rms);
    const now = Date.now();

    if (!this.speaking) {
      this.preRoll.push(pcm);
      if (this.preRoll.length > PRE_ROLL_CHUNKS) this.preRoll.shift();
      if (rms >= VAD_START_RMS) {
        this.speaking = true;
        this.speechStartAt = now;
        this.lastVoiceAt = now;
        this.activeChunks = [...this.preRoll];
        this.preRoll = [];
        this.cb?.onSpeechStart();
      }
      return;
    }

    this.activeChunks.push(pcm);
    if (rms >= VAD_START_RMS * 0.72) {
      this.lastVoiceAt = now;
    }
    const elapsed = now - this.speechStartAt;
    const silence = now - this.lastVoiceAt;
    if (silence >= VAD_END_SILENCE_MS || elapsed >= VAD_MAX_UTTERANCE_MS) {
      if (elapsed - silence >= VAD_MIN_SPEECH_MS || elapsed >= 900) {
        this.emitUtterance();
      } else {
        // 过短的咳嗽/碰撞杂音直接丢弃
        this.speaking = false;
        this.activeChunks = [];
      }
    }
  }

  private emitUtterance(): void {
    const rate = this.ctx?.sampleRate ?? SAMPLE_RATE;
    const chunks = this.activeChunks;
    this.speaking = false;
    this.activeChunks = [];
    this.preRoll = [];
    this.paused = true;
    const wav = assembleWav(chunks, rate);
    this.cb?.onUtterance(wav);
  }
}

export function micErrorText(err: unknown): string {
  if (typeof window !== "undefined") {
    const md = (navigator as Navigator & { mediaDevices?: MediaDevices }).mediaDevices;
    if (!md || typeof md.getUserMedia !== "function") {
      return "这个浏览器不给网页用麦克风：换 Edge 或 Chrome，并且用 https 地址打开（http 只有本机 127.0.0.1 能开麦）";
    }
    if (!window.isSecureContext) {
      return "当前地址不是 HTTPS：Chrome 只在 https 或 127.0.0.1 下开麦克风。换成 https://本机IP:3001 再试，或者直接打字";
    }
  }
  const name = err instanceof DOMException ? err.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "麦克风被拒绝了：点地址栏左边的图标 → 网站设置 → 麦克风改成「允许」→ 刷新页面；也可以直接打字";
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") {
    return "没找到麦克风：确认耳机或麦克风插好，或者在系统设置里选对输入设备";
  }
  if (name === "NotReadableError" || name === "AbortError") {
    return "麦克风被别的程序占着（会议软件、录音机）：先关掉它再试";
  }
  return "打不开麦克风（" + (name || "未知原因") + "）：可以直接打字，不影响其他功能";
}
