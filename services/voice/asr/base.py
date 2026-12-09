"""ASR 契约：transcribe(audio, sr) -> Transcript。
audio 为单声道 PCM16 小端 bytes，sr 固定 16000。
识别失败不抛裸异常，一律 Transcript(ok=False, error=...)，由上层降级。"""
from __future__ import annotations

import io
import wave
from dataclasses import dataclass, field


@dataclass
class Transcript:
    text: str = ""
    tokens: list[str] = field(default_factory=list)
    confidence: float = 0.0
    provider: str = "whisper"
    latency_ms: int = 0
    ok: bool = True
    error: str | None = None
    low_confidence: bool = False
    speech_ratio: float = 1.0
    segments: list[dict] = field(default_factory=list)
    confidence_available: bool = True
    # 热词纠错命中（[{"from","to"}]）与专业词命中，供前端提示「已按护理词表纠正」。
    corrections: list[dict] = field(default_factory=list)
    hotwords: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"text": self.text, "confidence": round(self.confidence, 3),
                "low_confidence": self.low_confidence,
                "speech_ratio": round(self.speech_ratio, 3),
                "segments": self.segments,
                "confidence_available": self.confidence_available,
                "corrections": self.corrections, "hotwords": self.hotwords,
                "provider": self.provider, "latency_ms": self.latency_ms,
                "ok": self.ok, "error": self.error}


def pcm_to_wav(audio: bytes, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(audio)
    return buf.getvalue()


HALLUCINATION = ("谢谢观看", "字幕由", "请不吝点赞", "订阅", "转发", "打赏", "明镜与点点")
