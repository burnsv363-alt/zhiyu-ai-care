"""S5 语音输入：API 登录闸/大小上限/审计不记内容/原始ASR留痕；引擎 VAD 与幻觉过滤纯逻辑。
真模型不在单测里加载（首次识别时懒加载），引擎 HTTP 层用注入替身。"""
import math
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

from voice.asr.base import pcm_to_wav  # noqa: E402
from voice import server as vs  # noqa: E402
from voice.vad import EnergyVad  # noqa: E402


def tone_pcm(ms, amp=0.3, freq=440):
    n = 16000 * ms // 1000
    return struct.pack("<%dh" % n, *[int(amp * 32767 * math.sin(2 * math.pi * freq * i / 16000)) for i in range(n)])


def silence_pcm(ms):
    return b"\x00\x00" * (16000 * ms // 1000)


def wav(ms=500, amp=0.3):
    return pcm_to_wav(tone_pcm(ms, amp))


@pytest.fixture()
def voice_ok(monkeypatch):
    calls = []

    def fake(path, data=None, timeout=30.0):
        calls.append((path, data))
        if path == "/health":
            return {"ok": True, "engine": "whisper", "model": "small", "vad": "energy"}
        return {"ok": True, "text": "晚上不肯吃药", "provider": "whisper", "latency_ms": 123}

    monkeypatch.setattr("modules.voice._engine", fake)
    return calls


class TestVoiceApi:
    def test_requires_login(self, seeded):
        assert seeded.get("/api/voice/status").status_code == 401
        assert seeded.post("/api/voice/transcribe",
                           files={"audio": ("r.wav", wav(), "audio/wav")}).status_code == 401

    def test_status_available(self, seeded, login, voice_ok):
        login(seeded, "huli")
        r = seeded.get("/api/voice/status")
        assert r.status_code == 200
        body = r.json()
        assert body["available"] is True and body["model"] == "small"
        assert "本机" in body["note"]

    def test_status_engine_down(self, seeded, login, monkeypatch):
        def boom(*a, **k):
            raise OSError("connection refused")
        monkeypatch.setattr("modules.voice._engine", boom)
        login(seeded, "huli")
        body = seeded.get("/api/voice/status").json()
        assert body["available"] is False and "打字" in body["reason"]

    def test_transcribe_ok_and_audit_no_text(self, seeded, login, voice_ok, person_id):
        login(seeded, "huli")
        r = seeded.post("/api/voice/transcribe", files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 200 and r.json()["text"] == "晚上不肯吃药"
        assert voice_ok[0][0] == "/transcribe"
        login(seeded, "admin")
        rows = seeded.get("/api/admin/audit").json()["audit"]
        va = [a for a in rows if a["action"] == "voice_transcribe"]
        assert len(va) == 1
        assert "晚上不肯吃药" not in (va[0]["after"] or "") and va[0]["before"] is None
        assert "ok=True" in va[0]["after"]

    def test_transcribe_engine_down_soft_fail(self, seeded, login, monkeypatch):
        def boom(*a, **k):
            raise OSError("connection refused")
        monkeypatch.setattr("modules.voice._engine", boom)
        login(seeded, "huli")
        r = seeded.post("/api/voice/transcribe", files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 200
        assert r.json()["ok"] is False and "打字" in r.json()["error"]

    def test_transcribe_empty_rejected(self, seeded, login, voice_ok):
        login(seeded, "huli")
        r = seeded.post("/api/voice/transcribe", files={"audio": ("r.wav", b"", "audio/wav")})
        assert r.status_code == 400

    def test_transcribe_too_big_rejected(self, seeded, login, voice_ok):
        login(seeded, "huli")
        big = b"\x00" * (4 * 1024 * 1024 + 1)
        r = seeded.post("/api/voice/transcribe", files={"audio": ("r.wav", big, "audio/wav")})
        assert r.status_code == 400 and not voice_ok

    def test_engine_error_passthrough(self, seeded, login, monkeypatch):
        monkeypatch.setattr("modules.voice._engine",
                            lambda *a, **k: {"ok": False, "error": "音频需为 16kHz 单声道 PCM16 WAV"})
        login(seeded, "huli")
        r = seeded.post("/api/voice/transcribe", files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 200 and r.json()["ok"] is False

    def test_voice_draft_keeps_raw_asr_separate(self, seeded, login, person_id):
        login(seeded, "huli")
        r = seeded.post("/api/events/draft", json={
            "person_id": person_id, "action": "晚上不肯吃降压药",
            "source": "护理员语音记录", "asr_text": "晚上不肯吃降压要"})
        assert r.status_code == 200, r.text
        draft_id = r.json()["draft_id"]
        r = seeded.post("/api/events/confirm", json={"draft_id": draft_id, "readback_ok": True})
        assert r.status_code == 200, r.text
        from core import db
        conn = db.connect()
        try:
            ev = conn.execute("SELECT * FROM event WHERE id = ?", (r.json()["event_id"],)).fetchone()
            ut = conn.execute("SELECT * FROM utterance WHERE id = ?", (ev["utterance_id"],)).fetchone()
        finally:
            conn.close()
        assert ev["action"] == "晚上不肯吃降压药"
        assert ut["asr_text"] == "晚上不肯吃降压要" and ut["source"] == "护理员语音记录"

    def test_text_draft_utterance_defaults_to_action(self, seeded, login, person_id):
        login(seeded, "huli")
        r = seeded.post("/api/events/draft", json={"person_id": person_id, "action": "午饭吃了半碗"})
        draft_id = r.json()["draft_id"]
        r = seeded.post("/api/events/confirm", json={"draft_id": draft_id, "readback_ok": True})
        assert r.status_code == 200, r.text
        from core import db
        conn = db.connect()
        try:
            ev = conn.execute("SELECT * FROM event WHERE id = ?", (r.json()["event_id"],)).fetchone()
            ut = conn.execute("SELECT * FROM utterance WHERE id = ?", (ev["utterance_id"],)).fetchone()
        finally:
            conn.close()
        assert ut["asr_text"] == "午饭吃了半碗" and ut["source"] == "护理员文字记录"


class TestEngineLogic:
    def test_energy_vad_silence_no_segments(self):
        assert EnergyVad().segments(silence_pcm(1000)) == []

    def test_energy_vad_finds_speech(self):
        audio = silence_pcm(300) + tone_pcm(500) + silence_pcm(800)
        segs = EnergyVad().segments(audio)
        assert len(segs) == 1
        assert 200 <= segs[0].start_ms <= 400 and segs[0].end_ms >= 700

    def test_energy_vad_drops_too_short_blip(self):
        assert EnergyVad().segments(silence_pcm(300) + tone_pcm(100) + silence_pcm(800)) == []

    def test_wav_roundtrip(self):
        pcm = tone_pcm(200)
        assert vs._wav_to_pcm(pcm_to_wav(pcm)) == pcm

    def test_wav_wrong_rate_rejected(self):
        import io
        import wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(tone_pcm(200))
        with pytest.raises(ValueError):
            vs._wav_to_pcm(buf.getvalue())

    def test_wav_too_long_rejected(self):
        with pytest.raises(ValueError):
            vs._wav_to_pcm(pcm_to_wav(silence_pcm(91_000)))

    def test_silence_wav_no_model_call(self):
        r = vs.transcribe_wav(pcm_to_wav(silence_pcm(1000)))
        assert r["ok"] is True and r["text"] == "" and "没听到人声" in r["note"]
        assert vs.ADAPTER._m is None

    def test_busy_returns_soft_error(self):
        audio = pcm_to_wav(tone_pcm(500))
        assert vs._BUSY.acquire(blocking=False)
        try:
            r = vs.transcribe_wav(audio)
            assert r["ok"] is False and r["error"] == "busy"
        finally:
            vs._BUSY.release()

    def test_hallucination_discarded(self, monkeypatch):
        class FakeModel:
            def transcribe(self, *a, **k):
                return [type("S", (), {"text": "谢谢观看"})()], {}
        monkeypatch.setattr(vs.ADAPTER, "_m", FakeModel())
        r = vs.ADAPTER.transcribe(tone_pcm(500))
        assert r.ok is False and "幻觉" in r.error and r.text == ""

    def test_normal_transcript_passthrough(self, monkeypatch):
        class FakeModel:
            def transcribe(self, *a, **k):
                return [type("S", (), {"text": "老人今天喝了水"})()], {}
        monkeypatch.setattr(vs.ADAPTER, "_m", FakeModel())
        r = vs.ADAPTER.transcribe(tone_pcm(500))
        assert r.ok is True and r.text == "老人今天喝了水"


class TestConfidence:
    """S8 置信度闸：avg_logprob/no_speech_prob + VAD 语音占比；低置信不硬猜。"""

    @staticmethod
    def _model(segs):
        class FakeModel:
            def transcribe(self, *a, **k):
                return segs, {}
        return FakeModel()

    @staticmethod
    def _seg(text, lp=-0.2, ns=0.05):
        return type("S", (), {"text": text, "avg_logprob": lp, "no_speech_prob": ns,
                              "start": 0.0, "end": 1.0})()

    def test_clean_segment_confident(self, monkeypatch):
        monkeypatch.setattr(vs.ADAPTER, "_m", self._model([self._seg("我胸口压得慌", lp=-0.2, ns=0.05)]))
        r = vs.ADAPTER.transcribe(tone_pcm(500))
        assert r.ok and r.low_confidence is False
        assert 0.7 < r.confidence <= 1.0
        assert r.segments and r.segments[0]["avg_logprob"] == -0.2

    def test_high_no_speech_low_confidence(self, monkeypatch):
        monkeypatch.setattr(vs.ADAPTER, "_m", self._model([self._seg("嗯", lp=-0.2, ns=0.8)]))
        r = vs.ADAPTER.transcribe(tone_pcm(500))
        assert r.low_confidence is True

    def test_low_logprob_low_confidence(self, monkeypatch):
        monkeypatch.setattr(vs.ADAPTER, "_m", self._model([self._seg("含糊的话", lp=-1.5, ns=0.1)]))
        r = vs.ADAPTER.transcribe(tone_pcm(500))
        assert r.low_confidence is True

    def test_no_segments_low_confidence(self, monkeypatch):
        monkeypatch.setattr(vs.ADAPTER, "_m", self._model([]))
        r = vs.ADAPTER.transcribe(tone_pcm(500))
        assert r.text == "" and r.confidence == 0.0 and r.low_confidence is True

    def test_thresholds_env_tunable(self, monkeypatch):
        monkeypatch.setenv("WHISPER_LOW_NOSPEECH", "0.9")
        monkeypatch.setattr(vs.ADAPTER, "_m", self._model([self._seg("嗯", lp=-0.2, ns=0.8)]))
        r = vs.ADAPTER.transcribe(tone_pcm(500))
        assert r.low_confidence is False  # 阈值放宽后 0.8 不再触发

    def test_low_speech_ratio_marks_low_confidence(self, monkeypatch):
        monkeypatch.setattr(vs.ADAPTER, "_m", self._model([self._seg("凉")]))
        audio = silence_pcm(4000) + tone_pcm(400)  # 语音占比 ~0.09 < 0.25
        r = vs.transcribe_wav(pcm_to_wav(audio))
        assert r["ok"] and r["speech_ratio"] < 0.25 and r["low_confidence"] is True

    def test_short_noise_blip_ratio_marks_low_confidence(self, monkeypatch):
        """2 秒音频中仅有 ~0.47s 杂音（ratio ~0.235）也应走低置信兜底，避免误出幻觉短词。"""
        monkeypatch.setattr(vs.ADAPTER, "_m", self._model([self._seg("我修")]))
        audio = silence_pcm(1530) + tone_pcm(470)
        r = vs.transcribe_wav(pcm_to_wav(audio))
        assert r["ok"] and r["speech_ratio"] < 0.25 and r["low_confidence"] is True

    def test_silero_vad_passes_state_and_flushes_tail(self, monkeypatch, tmp_path):
        from voice.vad import SileroVad
        p = tmp_path / "silero.onnx"
        p.write_bytes(b"fake")
        feeds = []

        class FakeSess:
            def get_inputs(self):
                return [type("I", (), {"name": n})() for n in ("input", "state", "sr")]

            def run(self, _out, feed):
                feeds.append(feed)
                return [[[0.9]], feed["state"]]

        import types
        monkeypatch.setitem(sys.modules, "onnxruntime", types.SimpleNamespace(
            InferenceSession=lambda *a, **k: FakeSess()))
        vad = SileroVad(str(p))
        segs = vad.segments(tone_pcm(320))
        assert feeds and "state" in feeds[0] and str(feeds[0]["sr"].dtype) == "int64"
        assert len(segs) == 1 and segs[0].end_ms >= 300

    def test_silence_contract_fields(self):
        r = vs.transcribe_wav(pcm_to_wav(silence_pcm(1000)))
        assert r["confidence"] == 0.0 and r["low_confidence"] is True and r["segments"] == []


class TestEngineSwitch:
    """S9 引擎切换：VOICE_ENGINE 选基座；预载失败回退 whisper；置信度可用性进契约。"""

    def test_default_selects_whisper(self, monkeypatch):
        """2026-11-25 用户拍板：默认 whisper-small（置信度真实，红线要求低置信提示可诚实兑现）。"""
        monkeypatch.delenv("VOICE_ENGINE", raising=False)
        assert isinstance(vs._make_adapter(), vs.WhisperAdapter)

    def test_env_sensevoice_option(self, monkeypatch):
        monkeypatch.setenv("VOICE_ENGINE", "sensevoice")
        from voice.asr.sherpa import SherpaAdapter
        ad = vs._make_adapter()
        assert isinstance(ad, SherpaAdapter) and ad.engine == "sensevoice"

    def test_env_firered(self, monkeypatch):
        monkeypatch.setenv("VOICE_ENGINE", "firered")
        assert vs._make_adapter().engine == "firered"

    def test_preload_failure_falls_back_to_whisper(self, monkeypatch):
        from voice.asr.sherpa import SherpaAdapter

        def boom(self):
            raise RuntimeError("缺权重")

        bad = SherpaAdapter("sensevoice")
        monkeypatch.setattr(SherpaAdapter, "_load", boom)
        monkeypatch.setattr(vs, "ADAPTER", bad)
        monkeypatch.setattr(vs, "FALLBACK_NOTE", "")
        monkeypatch.setattr(vs.WhisperAdapter, "_load", lambda self: None)
        vs._preload()
        assert isinstance(vs.ADAPTER, vs.WhisperAdapter)
        assert "回退 whisper" in vs.FALLBACK_NOTE

    def test_confidence_available_in_contract(self):
        from voice.asr.base import Transcript
        assert Transcript().as_dict()["confidence_available"] is True
        assert Transcript(confidence_available=False).as_dict()["confidence_available"] is False

    def test_silence_branch_carries_confidence_available(self):
        r = vs.transcribe_wav(pcm_to_wav(silence_pcm(500)))
        assert r["confidence_available"] is True  # whisper 提供置信度


class TestVadPadding:
    """VAD 切段补上下文：吞首字（「或胸口压得慌」「我今而各赏午」）的根因是起句气口被切，
    不是模型变差。补的是原始音频，不是静音。"""

    def test_expand_recovers_head_audio(self):
        from voice.vad import Segment, expand_segments
        pcm = tone_pcm(1000)
        seg = Segment(start_ms=400, end_ms=800, audio=pcm[400 * 32:800 * 32])
        out = expand_segments(pcm, [seg], 200)
        assert len(out) == 1
        assert (out[0].start_ms, out[0].end_ms) == (200, 1000)
        assert out[0].audio == pcm[200 * 32:1000 * 32]

    def test_expand_clamps_edges(self):
        from voice.vad import Segment, expand_segments
        pcm = tone_pcm(500)
        out = expand_segments(pcm, [Segment(start_ms=0, end_ms=500, audio=pcm)], 300)
        assert (out[0].start_ms, out[0].end_ms) == (0, 500)

    def test_expand_merges_overlapping_spans(self):
        from voice.vad import Segment, expand_segments
        pcm = tone_pcm(2000)
        a = Segment(start_ms=400, end_ms=700, audio=pcm[400 * 32:700 * 32])
        b = Segment(start_ms=800, end_ms=1100, audio=pcm[800 * 32:1100 * 32])
        out = expand_segments(pcm, [a, b], 200)
        assert len(out) == 1  # 700+200 > 800-200，合并后不重复喂同一段音频
        assert (out[0].start_ms, out[0].end_ms) == (200, 1300)

    def test_expand_zero_pad_is_noop(self):
        from voice.vad import Segment, expand_segments
        segs = [Segment(start_ms=0, end_ms=100, audio=b"\x00\x00" * 1600)]
        assert expand_segments(b"\x00\x00" * 16000, segs, 0) == segs

    def test_energy_tail_segment_has_real_start(self):
        """收尾段起点曾被写死 0，导致 padding 取错音频（多取开头、少取结尾）。"""
        audio = silence_pcm(300) + tone_pcm(500) + silence_pcm(50)
        segs = EnergyVad().segments(audio)
        assert segs and segs[-1].start_ms >= 250


class TestGlossary:
    """热词纠错：只改长串词组，不动危险词，可一键关闭。"""

    def test_fixes_henan_words(self):
        from voice.asr import glossary
        text, hits = glossary.correct("我今而各赏午没吃饭")
        assert text == "我今儿个晌午没吃饭"
        assert hits and all(h["to"] != h["from"] for h in hits)

    def test_fixes_swallowed_head(self):
        from voice.asr import glossary
        assert glossary.correct("或胸口压得慌,喘不上来气。")[0] == "我胸口压得慌,喘不上来气。"
        assert glossary.correct("或这腿疼得厉害")[0] == "我这腿疼得厉害"
        # 真实的「或者」不能被改
        assert glossary.correct("或者我想回老家")[0] == "或者我想回老家"
        # 幻觉虚词删掉
        assert glossary.correct("娘,我今儿个晌午没吃饭")[0] == "我今儿个晌午没吃饭"

    def test_keeps_danger_words_intact(self):
        from voice.asr import glossary
        assert glossary.correct("我胸口压得慌")[0] == "我胸口压得慌"
        assert glossary.correct("我这腿疼得厉害")[0] == "我这腿疼得厉害"

    def test_can_disable(self, monkeypatch):
        from voice.asr import glossary
        monkeypatch.setenv("VOICE_GLOSSARY", "0")
        assert glossary.correct("我今而各赏午没吃饭") == ("我今而各赏午没吃饭", [])

    def test_hotword_hits(self):
        from voice.asr import glossary
        assert "压疮" in glossary.hotword_hits("屁股上好像有压疮")
        assert glossary.hotword_hits("今天天气不错") == []


class TestVoicePolish:
    """ASR 大模型方言谐音兜底：低置信触发、高危词硬保护、绝不覆盖原文。"""

    def test_auto_polish_threshold(self, monkeypatch):
        from core import voice_polish
        monkeypatch.delenv("VOICE_LLM_ALWAYS", raising=False)
        monkeypatch.setenv("VOICE_LLM_THRESHOLD", "0.85")
        assert voice_polish.should_auto_polish({"ok": True, "text": "俺胸口亚得慌", "confidence": 0.72, "low_confidence": False})
        assert voice_polish.should_auto_polish({"ok": True, "text": "俺胸口亚得慌", "confidence": 0.95, "low_confidence": True})
        assert not voice_polish.should_auto_polish({"ok": True, "text": "我想喝点温水", "confidence": 0.92, "low_confidence": False})

    def test_polish_restores_homophone_and_guards_danger_words(self, monkeypatch):
        from core import voice_polish
        monkeypatch.setenv("VOICE_LLM_POLISH", "1")
        monkeypatch.setenv("ASSIST_LLM_ENABLED", "1")
        monkeypatch.setenv("ASSIST_LLM_DEPLOYMENT_APPROVED", "1")
        monkeypatch.setenv("ASSIST_LLM_BASE_URL", "https://api.deepseek.com/v1")
        monkeypatch.setenv("ASSIST_LLM_MODEL", "deepseek-chat")
        monkeypatch.setenv("ASSIST_LLM_API_KEY", "sk-test-only")

        ok_res = voice_polish.polish(
            "俺胸口亚得慌，喘不上来气",
            transport=lambda cfg, msgs, to: '{"suggested":"俺胸口压得慌，喘不上来气。","changed":true,"reason":"亚→压"}',
        )
        assert ok_res is not None
        assert ok_res["suggested"] == "俺胸口压得慌，喘不上来气。"
        assert ok_res["changed"] is True

        # 如果模型把高危词「胸口」删掉/改没，必须被硬保护拒掉
        bad_res = voice_polish.polish(
            "俺胸口压得慌",
            transport=lambda cfg, msgs, to: '{"suggested":"俺心里有点累","changed":true,"reason":"顺句"}',
        )
        assert bad_res is None
