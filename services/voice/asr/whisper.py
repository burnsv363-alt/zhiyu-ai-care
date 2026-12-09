"""faster-whisper 本地适配器（自旧版移植）：必须 VAD 前置，否则静音段会幻觉。
模型走仓库内 models/hf 缓存并默认离线；有 cu12 运行库走 GPU，缺 DLL 自动退 CPU。
WHISPER_MODEL 可指模型名（tiny/base/small）或 S7 微调后的 CTranslate2 目录。"""
from __future__ import annotations

import glob
import math
import os
import time

from . import glossary
from .base import HALLUCINATION, Transcript, pcm_to_wav


def _to_simplified(text: str) -> str:
    try:
        from zhconv import convert

        return convert(text, "zh-cn")
    except Exception:  # noqa: BLE001
        return text


class WhisperAdapter:
    name = "whisper"

    def __init__(self, model: str | None = None) -> None:
        self.model_name = model or os.getenv("WHISPER_MODEL", "small")
        self._m = None
        self.device = "cpu"
        self.fell_back_to_cpu = False

    @staticmethod
    def _ensure_hf_home() -> None:
        # huggingface.co 直连常超时；缓存已有 tiny/base/small，存在即离线，避免启动等连接超时。
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))))
        hf_home = os.path.join(root, "models", "hf")
        os.environ.setdefault("HF_HOME", hf_home)
        if os.path.isdir(os.path.join(hf_home, "hub")):
            os.environ.setdefault("HF_HUB_OFFLINE", "1")

    @staticmethod
    def _cuda_bin_dirs() -> list[str]:
        # ctranslate2 用 ctypes 搜索 cublas64_12.dll / cudnn64_9.dll；
        # 既兼容单独安装的 nvidia-*-cu12，也兼容 PyTorch CUDA 轮子自带的 torch/lib。
        try:
            import site

            dirs: list[str] = []
            for r in site.getsitepackages():
                if os.path.isdir(os.path.join(r, "nvidia")):
                    dirs += glob.glob(os.path.join(r, "nvidia", "*", "bin"))
                torch_lib = os.path.join(r, "torch", "lib")
                if os.path.isdir(torch_lib):
                    dirs.append(torch_lib)
            has = [d for d in dirs if os.path.isfile(os.path.join(d, "cublas64_12.dll"))]
            rest = [d for d in dirs if d not in has]
            return has + rest
        except Exception:  # noqa: BLE001
            return []

    def _load(self):
        if self._m is None:
            self._ensure_hf_home()
            from faster_whisper import WhisperModel

            dirs = self._cuda_bin_dirs()
            if dirs:
                os.environ["PATH"] = os.pathsep.join(dirs + [os.environ.get("PATH", "")])
                if hasattr(os, "add_dll_directory"):
                    for d in dirs:
                        try:
                            os.add_dll_directory(d)
                        except OSError:
                            pass
            # 显式判断设备，不赌 auto：缺 cublas64_12.dll 时 auto 会挑 CUDA 然后在推理期炸。
            device = os.getenv("WHISPER_DEVICE") or ("cuda" if dirs else "cpu")
            compute = os.getenv("WHISPER_COMPUTE", "int8")
            try:
                self._m = WhisperModel(self.model_name, device=device, compute_type=compute)
                self.device = device
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                if "cublas" not in msg and "cudnn" not in msg and "CUDA" not in msg:
                    raise
                self._m = WhisperModel(self.model_name, device="cpu", compute_type="int8")
                self.device = "cpu"
                self.fell_back_to_cpu = True
        return self._m

    @staticmethod
    def _as_input(audio: bytes, sr: int):
        # PCM16 直接转 float32 喂模型：不落临时 wav，也绕开 av 版本解码差异。
        try:
            import numpy as np

            return np.frombuffer(audio[: len(audio) // 2 * 2], dtype="<i2").astype("float32") / 32768.0
        except Exception:  # noqa: BLE001
            return pcm_to_wav(audio, sr)

    def transcribe(self, audio: bytes, sr: int = 16000) -> Transcript:
        # 引导输出简体：small 模型默认吐繁体，老人和护理员看的是简体界面。
        t0 = time.perf_counter()
        try:
            m = self._load()
            segs, _info = m.transcribe(self._as_input(audio, sr), language="zh", vad_filter=True,
                                       beam_size=int(os.getenv("WHISPER_BEAM", "1")),
                                       condition_on_previous_text=False,
                                       initial_prompt=os.getenv(
                                           "WHISPER_INITIAL_PROMPT",
                                           "以下是普通话的句子，请用简体中文转写。"))
            seg_list = []
            parts = []
            for s in segs:
                parts.append(s.text)
                seg_list.append({
                    "start_ms": int(float(getattr(s, "start", 0.0)) * 1000),
                    "end_ms": int(float(getattr(s, "end", 0.0)) * 1000),
                    "text": s.text,
                    "avg_logprob": round(float(getattr(s, "avg_logprob", 0.0)), 4),
                    "no_speech_prob": round(float(getattr(s, "no_speech_prob", 0.0)), 4),
                })
            text = "".join(parts).strip()
        except Exception as e:  # noqa: BLE001
            return Transcript(provider=self.name, ok=False, error=f"{type(e).__name__}: {e}")
        text = _to_simplified(text)
        # 热词纠错放在幻觉检查之前：只改词组，不动危险词，改完仍要过幻觉闸。
        text, corrections = glossary.correct(text)
        ms = int((time.perf_counter() - t0) * 1000)
        bad = [w for w in HALLUCINATION if w in text]
        if bad:
            return Transcript(text="", provider=self.name, ok=False,
                              error=f"疑似幻觉，已丢弃：{bad[0]}",
                              low_confidence=True, segments=seg_list, latency_ms=ms)
        # 置信度=exp(平均 avg_logprob)×(1−最大 no_speech_prob)；低置信闸阈值见手册 §4.1（实测定标）。
        if seg_list:
            mean_lp = sum(s["avg_logprob"] for s in seg_list) / len(seg_list)
            max_ns = max(s["no_speech_prob"] for s in seg_list)
            confidence = max(0.0, min(1.0, math.exp(mean_lp) * (1.0 - max_ns)))
            low = (max_ns > float(os.getenv("WHISPER_LOW_NOSPEECH", "0.5"))
                   or mean_lp < float(os.getenv("WHISPER_LOW_LOGPROB", "-1.0")))
        else:
            confidence, low = 0.0, True
        return Transcript(text=text, confidence=confidence, low_confidence=low,
                          segments=seg_list, provider=self.name, latency_ms=ms,
                          corrections=corrections, hotwords=glossary.hotword_hits(text))
