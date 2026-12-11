"""Edge0/Audio8-TTS-Realistic-Air (0.6B, Apache 2.0) 本地零样本音色克隆适配器。

设计原则：
1. 零新增硬依赖：未安装 torch / transformers / soundfile 或未下载权重时，
   服务照常启动，status 诚实回报 tts_available=False，前端自动回退浏览器播报。
2. 院内闭环：参考音频与合成缓存全部落在本地 data/ 目录，不出院。
3. 常用安抚语命中本地 WAV 缓存后 <20ms 返回，避免重复推理；撤回授权时按前缀物理清空缓存。

环境变量：
- TTS_ENGINE: auto（默认）/ audio8 / off
- AUDIO8_MODEL_DIR: 本地权重目录（优先，默认 <repo>/models/Audio8-TTS-Realistic-Air）
- AUDIO8_MODEL_ID: Hugging Face 模型 ID（默认 Edge0/Audio8-TTS-Realistic-Air）
- AUDIO8_ALLOW_DOWNLOAD: 设为 1 时允许首次推理自动从 HF（或 HF_ENDPOINT 镜像）拉取权重
- AUDIO8_DEVICE: auto（默认，有 CUDA 走 cuda 否则 cpu）/ cuda / cpu
- TTS_CACHE_DIR: 合成缓存目录（默认 <repo>/data/tts_cache）
"""
from __future__ import annotations

import hashlib
import io
import os
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MODEL_ID = "Edge0/Audio8-TTS-Realistic-Air"


def _default_cache_dir() -> Path:
    raw = os.environ.get("TTS_CACHE_DIR", "").strip()
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else (ROOT / p)
    return ROOT / "data" / "tts_cache"


def _default_model_dir() -> Path:
    raw = os.environ.get("AUDIO8_MODEL_DIR", "").strip()
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else (ROOT / p)
    return ROOT / "models" / "Audio8-TTS-Realistic-Air"


class Audio8TtsAdapter:
    name = "audio8"

    def __init__(self) -> None:
        self.engine_mode = os.environ.get("TTS_ENGINE", "auto").strip().lower()
        self.model_id = os.environ.get("AUDIO8_MODEL_ID", DEFAULT_MODEL_ID).strip() or DEFAULT_MODEL_ID
        self.model_dir = _default_model_dir()
        self.allow_download = os.environ.get("AUDIO8_ALLOW_DOWNLOAD", "0").strip() == "1"
        self.device_pref = os.environ.get("AUDIO8_DEVICE", "auto").strip().lower()
        self.cache_dir = _default_cache_dir()
        self._lock = threading.Lock()
        self._model = None
        self._processor = None
        self._device = "cpu"
        self._load_error = ""

    @property
    def model_name(self) -> str:
        return self.model_dir.name if self.model_dir.exists() else self.model_id

    def _model_source(self) -> str | None:
        if self.model_dir.exists() and any(self.model_dir.iterdir()):
            return str(self.model_dir)
        if self.allow_download:
            return self.model_id
        return None

    def _deps_ready(self) -> tuple[bool, str]:
        if self.engine_mode in ("off", "0", "false", "none"):
            return False, "TTS_ENGINE 已设为关闭"
        for mod in ("torch", "transformers", "soundfile"):
            try:
                __import__(mod)
            except Exception:  # noqa: BLE001
                return False, f"缺少 Python 依赖 {mod}（请按部署指南安装 Audio8-TTS 环境）"
        if self._model_source() is None:
            return (
                False,
                f"未检测到本地模型目录 {self.model_dir.name}（请下载 {self.model_id} 或设置 AUDIO8_ALLOW_DOWNLOAD=1）",
            )
        return True, ""

    def status(self) -> dict:
        ok, reason = self._deps_ready()
        if self._load_error:
            ok, reason = False, self._load_error
        return {
            "tts_available": ok,
            "tts_engine": self.name if ok else "off",
            "tts_model": self.model_name,
            "tts_loaded": self._model is not None,
            "tts_device": self._device,
            "tts_reason": reason,
        }

    def _load(self) -> None:
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            ok, reason = self._deps_ready()
            if not ok:
                raise RuntimeError(reason)
            src = self._model_source()
            assert src is not None
            try:
                import torch  # type: ignore[import-not-found]
                from transformers import AutoModel, AutoProcessor  # type: ignore[import-not-found]

                if self.device_pref == "cuda" or (self.device_pref == "auto" and torch.cuda.is_available()):
                    device = "cuda"
                    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
                else:
                    device = "cpu"
                    dtype = torch.float32

                processor = AutoProcessor.from_pretrained(src, trust_remote_code=True)
                model = AutoModel.from_pretrained(src, trust_remote_code=True, dtype=dtype)
                model = model.to(device)
                model.eval()
                self._processor = processor
                self._model = model
                self._device = device
                self._load_error = ""
            except Exception as e:  # noqa: BLE001
                self._load_error = f"Audio8-TTS 模型加载失败：{type(e).__name__}: {e}"
                raise RuntimeError(self._load_error) from e

    def _cache_file(self, cache_prefix: str, ref_audio_path: str, ref_text: str, text: str) -> Path:
        safe_prefix = "".join(ch for ch in (cache_prefix or "voice") if ch.isalnum() or ch in ("-", "_"))[:40] or "voice"
        h = hashlib.sha256(f"{ref_audio_path}\n{ref_text}\n{text}".encode("utf-8")).hexdigest()[:24]
        return self.cache_dir / f"{safe_prefix}_{h}.wav"

    def clear_cache(self, prefix: str) -> int:
        safe_prefix = "".join(ch for ch in (prefix or "") if ch.isalnum() or ch in ("-", "_"))[:40]
        if not safe_prefix or not self.cache_dir.exists():
            return 0
        removed = 0
        for p in self.cache_dir.glob(f"{safe_prefix}_*.wav"):
            try:
                p.unlink(missing_ok=True)
                removed += 1
            except OSError:
                pass
        return removed

    def synthesize(self, text: str, ref_audio_path: str, ref_text: str, cache_prefix: str = "") -> tuple[bytes, int, bool]:
        """返回 (wav_bytes, latency_ms, cache_hit)。"""
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("播报文字不能为空")
        if len(clean_text) > 260:
            raise ValueError("单次亲情播报最长 260 字")
        ref_path = Path(ref_audio_path)
        if not ref_path.is_file():
            raise ValueError("参考音频文件不存在，请重新上传亲情音色样本")

        cache_path = self._cache_file(cache_prefix, str(ref_path), ref_text, clean_text)
        t0 = time.perf_counter()
        if cache_path.is_file():
            return cache_path.read_bytes(), int((time.perf_counter() - t0) * 1000), True

        self._load()
        assert self._model is not None and self._processor is not None

        import numpy as np  # type: ignore[import-not-found]
        import soundfile as sf  # type: ignore[import-not-found]
        import torch  # type: ignore[import-not-found]

        ref_audio, ref_sr = sf.read(str(ref_path), dtype="float32")
        if ref_audio.ndim > 1:
            ref_audio = ref_audio.mean(axis=1)

        with torch.inference_mode():
            # 兼容 Audio8-TTS-Realistic-Air 官方 Hugging Face AutoModel/AutoProcessor 推理契约
            if hasattr(self._model, "synthesize"):
                out = self._model.synthesize(
                    text=clean_text,
                    reference_audio=ref_audio,
                    reference_sr=ref_sr,
                    reference_text=ref_text,
                )
            else:
                inputs = self._processor(
                    text=clean_text,
                    reference_audio=ref_audio,
                    sampling_rate=ref_sr,
                    reference_text=ref_text,
                    return_tensors="pt",
                )
                inputs = {k: v.to(self._device) if hasattr(v, "to") else v for k, v in inputs.items()}
                out = self._model.generate(**inputs)

        if isinstance(out, tuple) and len(out) == 2:
            wav_arr, out_sr = out[0], int(out[1])
        elif isinstance(out, dict):
            wav_arr = out.get("audio") if out.get("audio") is not None else out.get("waveform")
            out_sr = int(out.get("sampling_rate") or out.get("sample_rate") or 44100)
        else:
            wav_arr = out
            out_sr = int(getattr(self._model.config, "sampling_rate", 44100))

        if hasattr(wav_arr, "detach"):
            wav_arr = wav_arr.detach().float().cpu().numpy()
        wav_arr = np.asarray(wav_arr, dtype=np.float32).squeeze()
        wav_arr = np.clip(wav_arr, -1.0, 1.0)
        pcm16 = (wav_arr * 32767.0).astype(np.int16)

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(out_sr)
            wf.writeframes(pcm16.tobytes())
        wav_bytes = buf.getvalue()

        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            cache_path.write_bytes(wav_bytes)
        except OSError:
            pass

        return wav_bytes, int((time.perf_counter() - t0) * 1000), False


def make_tts_adapter() -> Audio8TtsAdapter:
    return Audio8TtsAdapter()
