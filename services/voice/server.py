"""S5 本地语音引擎服务：零新增依赖（stdlib http.server），只绑 127.0.0.1。
唯一调用方是本机 API（登录闸在 API 侧）；音频只在院内处理，不出院。
跑法：cd services && python -m voice.server   （pnpm dev 自动拉起，端口 VOICE_PORT 默认 8010）"""
from __future__ import annotations

import io
import json
import os
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .asr.whisper import WhisperAdapter
from .tts import make_tts_adapter
from .vad import expand_segments, get_vad

MAX_AUDIO_BYTES = 4 * 1024 * 1024
MAX_JSON_BYTES = 64 * 1024
MAX_SECONDS = 90
SR = 16000


def _make_adapter():
    # 2026-11-25 用户拍板：默认 whisper-small——方案红线要求 ASR 给出真实置信度与低置信提示，
    # SenseVoice(sherpa) 不暴露置信度，无法诚实兑现；whisper 慢一些（p95≈2.4s）但置信度真实。
    # VOICE_ENGINE=sensevoice 可切回（仅速度优先的内部试用）。
    engine = os.getenv("VOICE_ENGINE", "whisper").lower()
    if engine in ("sensevoice", "firered"):
        from .asr.sherpa import SherpaAdapter
        return SherpaAdapter(engine)
    return WhisperAdapter()


ADAPTER = _make_adapter()
FALLBACK_NOTE = ""
VAD = get_vad()
TTS = make_tts_adapter()
_BUSY = threading.Lock()
_TTS_BUSY = threading.Lock()


def _preload():
    global ADAPTER, FALLBACK_NOTE
    try:
        ADAPTER._load()
    except Exception as e:  # noqa: BLE001
        if isinstance(ADAPTER, WhisperAdapter):
            print(f"[voice] whisper 预载失败：{e}", flush=True)
            return
        FALLBACK_NOTE = f"{ADAPTER.name} 加载失败（{type(e).__name__}），已回退 whisper 兜底"
        print(f"[voice] {FALLBACK_NOTE}", flush=True)
        ADAPTER = WhisperAdapter()
        try:
            ADAPTER._load()
        except Exception as e2:  # noqa: BLE001
            print(f"[voice] whisper 兜底预载也失败：{e2}", flush=True)


def _wav_to_pcm(body: bytes) -> bytes:
    with wave.open(io.BytesIO(body), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SR:
            raise ValueError("音频需为 16kHz 单声道 PCM16 WAV")
        frames = w.readframes(w.getnframes())
    if len(frames) > MAX_SECONDS * SR * 2:
        raise ValueError(f"录音最长 {MAX_SECONDS} 秒")
    return frames


def transcribe_wav(body: bytes) -> dict:
    pcm = _wav_to_pcm(body)
    segments = VAD.segments(pcm)
    if not segments:
        return {"ok": True, "text": "", "provider": ADAPTER.name, "latency_ms": 0,
                "confidence": 0.0, "low_confidence": True, "speech_ratio": 0.0, "segments": [],
                "confidence_available": getattr(ADAPTER, "provides_confidence", True),
                "note": "没听到人声，请靠近麦克风再说一次"}
    total_ms = len(pcm) * 1000 // (SR * 2)
    speech_ms = sum(s.end_ms - s.start_ms for s in segments)
    ratio = speech_ms / total_ms if total_ms else 0.0
    # 语音占比按原始 VAD 段算（真实说了多久）；padding 只给模型补上下文，不参与占比。
    segments = expand_segments(pcm, segments, int(os.environ.get("VOICE_VAD_PAD_MS", "200")))
    speech = b"".join(s.audio for s in segments)
    # 单人推理排队：最多等 25 秒再报忙，避免两位护理员同时说话就撞车。
    if not _BUSY.acquire(timeout=float(os.environ.get("VOICE_QUEUE_WAIT", "25"))):
        return {"ok": False, "error": "busy", "note": "前一条识别还在进行，请稍候再试"}
    try:
        result = ADAPTER.transcribe(speech, SR).as_dict()
    finally:
        _BUSY.release()
    # VAD 语音时长占比过低（大段静音/短暂杂音里夹一点声音）也按低置信处理，不硬猜。
    # 实测 2 秒背景杂音曾测出 ratio=0.235 在 0.15 下误通过，收紧到 0.25 并保留环境变量可调。
    result["speech_ratio"] = round(ratio, 3)
    if ratio < float(os.environ.get("VOICE_MIN_SPEECH_RATIO", "0.25")):
        result["low_confidence"] = True
    return result


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, obj: dict) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _wav(self, wav_bytes: bytes, latency_ms: int, cache_hit: bool) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(wav_bytes)))
        self.send_header("X-TTS-Latency-Ms", str(latency_ms))
        self.send_header("X-TTS-Cache-Hit", "1" if cache_hit else "0")
        self.end_headers()
        self.wfile.write(wav_bytes)

    def _read_json(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_JSON_BYTES:
            self._json(400, {"ok": False, "error": "请求体为空或超过大小上限"})
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:  # noqa: BLE001
            self._json(400, {"ok": False, "error": "请求 JSON 格式错误"})
            return None

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            tts_info = TTS.status()
            self._json(200, {
                "ok": True,
                "service": "zhiyu-voice",
                "engine": ADAPTER.name,
                "model": ADAPTER.model_name,
                "vad": VAD.name,
                "device": getattr(ADAPTER, "device", "cpu"),
                "loaded": getattr(ADAPTER, "_m", None) is not None or getattr(ADAPTER, "_rec", None) is not None,
                "fell_back_to_cpu": getattr(ADAPTER, "fell_back_to_cpu", False),
                "fallback_note": FALLBACK_NOTE,
                **tts_info,
            })
        else:
            self._json(404, {"ok": False, "error": "not_found"})

    def do_POST(self):  # noqa: N802
        if self.path == "/transcribe":
            self._handle_transcribe()
        elif self.path == "/speak":
            self._handle_speak()
        elif self.path == "/tts-cache/clear":
            self._handle_clear_cache()
        else:
            self._json(404, {"ok": False, "error": "not_found"})

    def _handle_transcribe(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_AUDIO_BYTES:
            self._json(400, {"ok": False, "error": "录音为空或超过大小上限"})
            return
        body = self.rfile.read(length)
        try:
            result = transcribe_wav(body)
        except ValueError as e:
            self._json(400, {"ok": False, "error": str(e)})
            return
        except Exception:  # noqa: BLE001
            self._json(500, {"ok": False, "error": "识别失败，请重试或改用打字"})
            return
        self._json(200, result)

    def _handle_speak(self) -> None:
        payload = self._read_json()
        if payload is None:
            return
        tts_info = TTS.status()
        if not tts_info["tts_available"]:
            self._json(503, {"ok": False, "error": tts_info["tts_reason"] or "本地亲情音色引擎未启用"})
            return
        text = str(payload.get("text") or "").strip()
        ref_audio_path = str(payload.get("ref_audio_path") or "").strip()
        ref_text = str(payload.get("ref_text") or "").strip()
        cache_prefix = str(payload.get("cache_prefix") or "").strip()
        if not _TTS_BUSY.acquire(timeout=float(os.environ.get("TTS_QUEUE_WAIT", "30"))):
            self._json(503, {"ok": False, "error": "亲情音色合成排队中，请稍候再试"})
            return
        try:
            wav_bytes, latency_ms, cache_hit = TTS.synthesize(
                text=text,
                ref_audio_path=ref_audio_path,
                ref_text=ref_text,
                cache_prefix=cache_prefix,
            )
        except ValueError as e:
            self._json(400, {"ok": False, "error": str(e)})
            return
        except RuntimeError as e:
            self._json(503, {"ok": False, "error": str(e)})
            return
        except Exception:  # noqa: BLE001
            self._json(500, {"ok": False, "error": "亲情音色合成失败，已回退系统播报"})
            return
        finally:
            _TTS_BUSY.release()
        self._wav(wav_bytes, latency_ms, cache_hit)

    def _handle_clear_cache(self) -> None:
        payload = self._read_json()
        if payload is None:
            return
        prefix = str(payload.get("prefix") or "").strip()
        removed = TTS.clear_cache(prefix)
        self._json(200, {"ok": True, "removed": removed})

    def log_message(self, fmt, *args):  # 精简访问日志
        print(f"[voice] {self.address_string()} {fmt % args}", flush=True)


def main() -> None:
    port = int(os.environ.get("VOICE_PORT", "8010"))
    # 冷启动加载（CUDA 初始化可达分钟级）放在启动期，不让第一条用户请求扛。
    threading.Thread(target=_preload, daemon=True, name="asr-preload").start()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    tts_info = TTS.status()
    print(
        f"[voice] 本地语音引擎就绪 http://127.0.0.1:{port}（asr={ADAPTER.model_name} vad={VAD.name} "
        f"tts={tts_info['tts_engine']}:{tts_info['tts_model']}）",
        flush=True,
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
