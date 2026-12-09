"""VAD（自旧版移植）：优先 Silero（onnx），模型或依赖缺失退能量 VAD。
语音输入是辅助通道，任何缺失都不能让整条链哑火。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

FRAME_MS = 20
SR = 16000
FRAME = SR * FRAME_MS // 1000  # 320 samples


@dataclass
class Segment:
    start_ms: int
    end_ms: int
    audio: bytes


class EnergyVad:
    """零依赖兜底：短时能量。噪声大的走廊会误切，近场麦即可。"""

    name = "energy"

    def __init__(self, threshold: float = 0.02, silence_ms: int = 600, min_speech_ms: int = 200,
                 max_speech_ms: int = 15000) -> None:
        self.threshold = threshold
        self.silence_frames = silence_ms // FRAME_MS
        self.min_frames = min_speech_ms // FRAME_MS
        self.max_frames = max_speech_ms // FRAME_MS

    def segments(self, audio: bytes) -> list[Segment]:
        import array
        import math

        samples = array.array("h")
        samples.frombytes(audio[: len(audio) // 2 * 2])
        out: list[Segment] = []
        buf: list[bytes] = []
        silent = 0
        consumed = 0
        for i in range(0, len(samples) - FRAME + 1, FRAME):
            consumed = i + FRAME
            chunk = samples[i:consumed]
            rms = math.sqrt(sum(s * s for s in chunk) / FRAME) / 32768.0
            talking = rms >= self.threshold
            if talking:
                buf.append(chunk.tobytes())
                silent = 0
            elif buf:
                silent += 1
                buf.append(chunk.tobytes())
                if silent >= self.silence_frames or len(buf) >= self.max_frames:
                    if len(buf) - silent >= self.min_frames:
                        out.append(Segment(start_ms=(i - len(buf) * FRAME) * 1000 // SR,
                                           end_ms=i * 1000 // SR, audio=b"".join(buf)))
                    buf, silent = [], 0
        if len(buf) - silent >= self.min_frames:
            # 收尾段起点必须按「已消费样本数 − 缓冲区样本数」算，写死 0 会让 expand_segments 取错音频。
            begin = max(0, consumed - len(buf) * FRAME)
            out.append(Segment(start_ms=begin * 1000 // SR,
                               end_ms=(begin + len(buf) * FRAME) * 1000 // SR,
                               audio=b"".join(buf)))
        return out


class SileroVad:
    name = "silero"

    def __init__(self, model_path: str | None = None, threshold: float = 0.5) -> None:
        self.model_path = Path(model_path or os.getenv("SILERO_VAD_PATH", "models/silero_vad.onnx"))
        self.threshold = threshold
        self._sess = None

    def available(self) -> tuple[bool, str]:
        if not self.model_path.exists():
            return False, f"缺模型 {self.model_path}"
        try:
            import onnxruntime  # noqa: F401
        except Exception:  # noqa: BLE001
            return False, "缺 onnxruntime"
        return True, "ok"

    def _load(self):
        if self._sess is None:
            import onnxruntime as ort

            self._sess = ort.InferenceSession(str(self.model_path), providers=["CPUExecutionProvider"])
        return self._sess

    def segments(self, audio: bytes) -> list[Segment]:
        ok, _why = self.available()
        if not ok:
            return []
        import array
        import numpy as np

        sess = self._load()
        in_names = {inp.name for inp in sess.get_inputs()}
        win = 512 if ("state" in in_names or "h" in in_names) else FRAME
        samples = array.array("h")
        samples.frombytes(audio[: len(audio) // 2 * 2])
        sr_arr = np.array(SR, dtype=np.int64)
        state = np.zeros((2, 1, 128), dtype=np.float32) if "state" in in_names else None
        h = np.zeros((2, 1, 64), dtype=np.float32) if "h" in in_names else None
        c = np.zeros((2, 1, 64), dtype=np.float32) if "c" in in_names else None
        out: list[Segment] = []
        start = None
        try:
            for i in range(0, len(samples) - win + 1, win):
                x = np.asarray([s / 32768.0 for s in samples[i:i + win]], dtype=np.float32).reshape(1, win)
                feed: dict = {"input": x, "sr": sr_arr}
                if state is not None:
                    feed["state"] = state
                elif h is not None and c is not None:
                    feed["h"] = h
                    feed["c"] = c
                res = sess.run(None, feed)
                prob = float(np.asarray(res[0]).reshape(-1)[0])
                if state is not None and len(res) >= 2:
                    state = res[1]
                elif h is not None and c is not None and len(res) >= 3:
                    h, c = res[1], res[2]
                if prob >= self.threshold and start is None:
                    start = i
                elif prob < self.threshold and start is not None:
                    if (i - start) * 1000 // SR >= 200:
                        out.append(Segment(start * 1000 // SR, i * 1000 // SR,
                                           samples[start:i].tobytes()))
                    start = None
            if start is not None and (len(samples) - start) * 1000 // SR >= 200:
                out.append(Segment(start * 1000 // SR, len(samples) * 1000 // SR,
                                   samples[start:].tobytes()))
        except Exception:  # noqa: BLE001
            return EnergyVad().segments(audio)
        return out


def expand_segments(pcm: bytes, segments: list[Segment], pad_ms: int) -> list[Segment]:
    """给每段前后补 pad_ms 上下文，并合并重叠区间。

    根因：VAD 判定起点时，起句的气口/清辅音能量低于阈值会被切掉，
    whisper 拿到的是「半截开头」，于是出现「或胸口压得慌」「我今而各赏午」这类吞首字。
    补回原始音频（不是补静音）才能救回来；补静音没有任何作用。
    """
    if pad_ms <= 0 or not segments:
        return segments
    bytes_per_ms = SR * 2 // 1000
    pad = pad_ms * bytes_per_ms
    spans: list[list[int]] = []
    for s in segments:
        a = max(0, s.start_ms * bytes_per_ms - pad)
        b = min(len(pcm), s.end_ms * bytes_per_ms + pad)
        b -= b % 2
        if b - a < 2:
            continue
        if spans and a <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    return [Segment(start_ms=a // bytes_per_ms, end_ms=b // bytes_per_ms, audio=pcm[a:b])
            for a, b in spans]


def get_vad(name: str | None = None):
    n = (name or os.getenv("VAD_PROVIDER", "auto")).lower()
    if n == "energy":
        return EnergyVad()
    s = SileroVad()
    ok, _why = s.available()
    return s if ok else EnergyVad()
