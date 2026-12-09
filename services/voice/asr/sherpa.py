"""sherpa-onnx 基座适配器（S9 横评）：SenseVoiceSmall / FireRedASR-AED-L int8 ONNX。
权重在 models/sherpa/<engine>/（gitignore，hf-mirror 下载）；缺包或缺权重如实报错，不降级硬猜。
置信度：引擎暴露 token logprobs（CTC ys_log_probs）时取 exp(均值)；不暴露则 provides_confidence=False，
低置信行为交给 VAD 占比闸+人工核对，报告里如实标注。"""
from __future__ import annotations

import math
import os
import re
import time

from . import glossary
from .base import Transcript

_TAG = re.compile(r"<\|[^|]*\|>")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def model_root() -> str:
    return os.getenv("SHERPA_MODEL_DIR", os.path.join(ROOT, "models", "sherpa"))


class SherpaAdapter:
    def __init__(self, engine: str) -> None:
        if engine not in ("sensevoice", "firered"):
            raise ValueError(f"未知 sherpa 基座 {engine}")
        self.name = engine
        self.engine = engine
        self.model_name = f"{engine}-int8-onnx"
        self._rec = None
        self.provides_confidence = False

    def _load(self):
        if self._rec is None:
            # System32 有 Windows 自带的旧 onnxruntime.dll（1.17），sherpa 按名搜索会劫持到它；
            # 显式全路径载入本 venv 的新版 DLL，sherpa 即绑定同名已加载模块。
            try:
                import ctypes

                import onnxruntime
                if hasattr(ctypes, "WinDLL"):
                    ctypes.WinDLL(os.path.join(os.path.dirname(onnxruntime.__file__),
                                               "capi", "onnxruntime.dll"))
            except (ImportError, OSError):
                pass
            import sherpa_onnx

            d = os.path.join(model_root(), self.engine)
            threads = int(os.getenv("SHERPA_THREADS", "4"))
            if self.engine == "sensevoice":
                self._rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                    model=os.path.join(d, "model.int8.onnx"),
                    tokens=os.path.join(d, "tokens.txt"),
                    num_threads=threads, language="zh", use_itn=True)
            else:
                self._rec = sherpa_onnx.OfflineRecognizer.from_fire_red_asr(
                    encoder=os.path.join(d, "encoder.int8.onnx"),
                    decoder=os.path.join(d, "decoder.int8.onnx"),
                    tokens=os.path.join(d, "tokens.txt"),
                    num_threads=threads)
        return self._rec

    def transcribe(self, audio: bytes, sr: int = 16000) -> Transcript:
        t0 = time.perf_counter()
        try:
            import numpy as np

            rec = self._load()
            samples = np.frombuffer(audio[: len(audio) // 2 * 2], dtype="<i2").astype("float32") / 32768.0
            stream = rec.create_stream()
            stream.accept_waveform(sr, samples)
            rec.decode_stream(stream)
            r = stream.result
            text = _TAG.sub("", r.text or "").strip()
            text, corrections = glossary.correct(text)
            hotwords = glossary.hotword_hits(text)
            lp = getattr(r, "ys_log_probs", None)
            if lp:
                mean_lp = sum(lp) / len(lp)
                confidence = max(0.0, min(1.0, math.exp(mean_lp)))
                low = mean_lp < float(os.getenv("SHERPA_LOW_LOGPROB", "-1.0"))
                self.provides_confidence = True
            else:
                confidence, low = 0.0, False
                self.provides_confidence = False
        except Exception as e:  # noqa: BLE001
            return Transcript(provider=self.name, ok=False, error=f"{type(e).__name__}: {e}")
        return Transcript(text=text, confidence=confidence, low_confidence=low,
                          confidence_available=self.provides_confidence,
                          provider=self.name, latency_ms=int((time.perf_counter() - t0) * 1000),
                          corrections=corrections, hotwords=hotwords)
