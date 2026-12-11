"use client";

import { api } from "./api";

export type SpeechMode = "family" | "browser";

export interface SpeakOptions {
  voiceId?: string;
  rate?: number;
  preferFamilyVoice?: boolean;
  onStart?: (mode: SpeechMode, label?: string) => void;
  onEnd?: () => void;
}

let activeAudio: HTMLAudioElement | null = null;
let activeUrl: string | null = null;
let speakSeq = 0;

function cleanupAudio(): void {
  if (activeAudio) {
    activeAudio.onended = null;
    activeAudio.onerror = null;
    try {
      activeAudio.pause();
    } catch {
      /* 忽略 */
    }
    activeAudio = null;
  }
  if (activeUrl) {
    URL.revokeObjectURL(activeUrl);
    activeUrl = null;
  }
}

/** 立即停止当前正在播放的亲情音色音频与浏览器系统朗读。 */
export function stopAllSpeech(): void {
  speakSeq += 1;
  cleanupAudio();
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}

function speakBrowser(text: string, seq: number, opts?: SpeakOptions): void {
  const synth = typeof window === "undefined" ? null : window.speechSynthesis;
  if (!synth || !text) {
    opts?.onEnd?.();
    return;
  }
  synth.cancel();
  const u = new SpeechSynthesisUtterance(text.slice(0, 260));
  u.lang = "zh-CN";
  u.rate = opts?.rate ?? 0.95;
  u.onend = () => {
    if (seq === speakSeq) opts?.onEnd?.();
  };
  u.onerror = () => {
    if (seq === speakSeq) opts?.onEnd?.();
  };
  opts?.onStart?.("browser");
  synth.speak(u);
}

/**
 * 统一语音播报入口：
 * 1. 若老人已授权亲情音色且本机 Audio8-TTS 可用，优先以家属音色播放；
 * 2. 若未授权、引擎未开启或网络/播放异常，自动无缝回退浏览器 speechSynthesis。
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

  if (personId && opts?.preferFamilyVoice !== false) {
    try {
      const { blob, label } = await api.voiceSpeak({
        person_id: personId,
        text: clean,
        voice_id: opts?.voiceId,
      });
      if (seq !== speakSeq) return "family";
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      activeAudio = audio;
      activeUrl = url;
      audio.onended = () => {
        if (seq === speakSeq) {
          cleanupAudio();
          opts?.onEnd?.();
        }
      };
      audio.onerror = () => {
        if (seq === speakSeq) {
          cleanupAudio();
          speakBrowser(clean, seq, opts);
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

  speakBrowser(clean, seq, opts);
  return "browser";
}
