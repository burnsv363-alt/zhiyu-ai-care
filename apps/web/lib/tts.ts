"use client";

import { api } from "./api";

export type SpeechMode = "family" | "native" | "browser";

export interface SpeakOptions {
  voiceId?: string;
  rate?: number;
  preferFamilyVoice?: boolean;
  forceTryFamily?: boolean;
  onStart?: (mode: SpeechMode, label?: string) => void;
  onEnd?: () => void;
}

interface ZhiYuNativeTtsBridge {
  speak(text: string, rate: number, utteranceId: string): boolean;
  stop(): void;
  isReady(): boolean;
}

declare global {
  interface Window {
    ZhiYuNativeTts?: ZhiYuNativeTtsBridge;
    __zhiyuNativeTtsDone?: (utteranceId: string) => void;
  }
}

let sharedAudio: HTMLAudioElement | null = null;
let activeUrl: string | null = null;
let speakSeq = 0;
let activeNativeId = "";
let activeNativeEnd: (() => void) | null = null;
let ttsEngineReady: boolean | null = null;

/** 同步后端 Audio8-TTS 可用状态，未开启时跳过无效网络请求以保留手机点击手势。 */
export function setTtsEngineReady(ready: boolean): void {
  ttsEngineReady = ready;
}

function getSharedAudio(): HTMLAudioElement {
  if (!sharedAudio) {
    sharedAudio = new Audio();
  }
  return sharedAudio;
}

function cleanupAudio(): void {
  if (sharedAudio) {
    sharedAudio.onended = null;
    sharedAudio.onerror = null;
    try {
      sharedAudio.pause();
      sharedAudio.removeAttribute("src");
    } catch {
      /* 忽略 */
    }
  }
  if (activeUrl) {
    URL.revokeObjectURL(activeUrl);
    activeUrl = null;
  }
}

function ensureNativeCallback(): void {
  if (typeof window === "undefined") return;
  if (!window.__zhiyuNativeTtsDone) {
    window.__zhiyuNativeTtsDone = (utteranceId: string) => {
      if (utteranceId && utteranceId === activeNativeId) {
        const cb = activeNativeEnd;
        activeNativeId = "";
        activeNativeEnd = null;
        cb?.();
      }
    };
  }
}

/** 立即停止当前正在播放的亲情音色音频、安卓原生朗读与浏览器系统朗读。 */
export function stopAllSpeech(): void {
  speakSeq += 1;
  activeNativeId = "";
  activeNativeEnd = null;
  cleanupAudio();
  if (typeof window !== "undefined") {
    try {
      window.ZhiYuNativeTts?.stop();
    } catch {
      /* 忽略 */
    }
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }
}

function pickChineseVoice(synth: SpeechSynthesis): SpeechSynthesisVoice | null {
  const voices = synth.getVoices();
  if (!voices || voices.length === 0) return null;
  return (
    voices.find((v) => /^zh[-_]CN/i.test(v.lang)) ??
    voices.find((v) => /^zh/i.test(v.lang)) ??
    null
  );
}

function speakLocal(text: string, seq: number, opts?: SpeakOptions): SpeechMode {
  if (typeof window === "undefined" || !text) {
    opts?.onEnd?.();
    return "browser";
  }

  // 1. 安卓 APK 内优先走系统原生 TextToSpeech（解决国内安卓 WebView speechSynthesis 无声问题）
  const nativeTts = window.ZhiYuNativeTts;
  if (nativeTts) {
    ensureNativeCallback();
    const uid = `u_${seq}_${Date.now()}`;
    try {
      const ok = nativeTts.speak(text.slice(0, 260), opts?.rate ?? 0.96, uid);
      if (ok) {
        activeNativeId = uid;
        activeNativeEnd = () => {
          if (seq === speakSeq) opts?.onEnd?.();
        };
        opts?.onStart?.("native");
        return "native";
      }
    } catch {
      /* 原生桥异常时退回浏览器朗读 */
    }
  }

  // 2. 浏览器 speechSynthesis（显式选取中文音色并恢复队列）
  const synth = "speechSynthesis" in window ? window.speechSynthesis : null;
  if (!synth) {
    opts?.onEnd?.();
    return "browser";
  }
  synth.cancel();
  const u = new SpeechSynthesisUtterance(text.slice(0, 260));
  u.lang = "zh-CN";
  u.rate = opts?.rate ?? 0.95;
  const zhVoice = pickChineseVoice(synth);
  if (zhVoice) {
    u.voice = zhVoice;
  }
  u.onend = () => {
    if (seq === speakSeq) opts?.onEnd?.();
  };
  u.onerror = () => {
    if (seq === speakSeq) opts?.onEnd?.();
  };
  opts?.onStart?.("browser");
  try {
    synth.resume();
  } catch {
    /* 忽略 */
  }
  synth.speak(u);
  return "browser";
}

/**
 * 统一语音播报入口：
 * 1. 若老人已授权亲情音色且本机 Audio8-TTS 可用，优先以家属音色播放；
 * 2. 若未授权或克隆引擎未开启，不发无效网络请求，同步走安卓原生 TTS 或浏览器朗读（保留用户点击手势）。
 */
export async function speakForPerson(
  personId: string | null | undefined,
  text: string,
  opts?: SpeakOptions,
): Promise<SpeechMode> {
  const clean = text.trim().slice(0, 260);
  if (!clean || typeof window === "undefined") {
    opts?.onEnd?.();
    return "browser";
  }

  stopAllSpeech();
  const seq = speakSeq;

  const shouldTryFamily =
    Boolean(personId) &&
    opts?.preferFamilyVoice !== false &&
    (opts?.forceTryFamily === true || ttsEngineReady === true);

  if (shouldTryFamily && personId) {
    // 在 await 前同步初始化共享 Audio 实例，尽量保留移动端播放解锁状态
    const audio = getSharedAudio();
    try {
      const { blob, label } = await api.voiceSpeak({
        person_id: personId,
        text: clean,
        voice_id: opts?.voiceId,
      });
      if (seq !== speakSeq) return "family";
      const url = URL.createObjectURL(blob);
      activeUrl = url;
      audio.src = url;
      audio.onended = () => {
        if (seq === speakSeq) {
          cleanupAudio();
          opts?.onEnd?.();
        }
      };
      audio.onerror = () => {
        if (seq === speakSeq) {
          cleanupAudio();
          speakLocal(clean, seq, opts);
        }
      };
      opts?.onStart?.("family", label);
      await audio.play();
      return "family";
    } catch {
      if (seq !== speakSeq) return "browser";
      cleanupAudio();
    }
  }

  return speakLocal(clean, seq, opts);
}
