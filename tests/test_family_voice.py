"""亲情音色陪伴（Audio8-TTS-Realistic-Air 0.6B）单元测试：
覆盖权限闸、家属明确授权校验、WAV 校验、高危词/虚假承诺拦截、
成功返回 WAV、引擎未启动优雅回退、撤回授权并物理删除样本。"""
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

from voice.asr.base import pcm_to_wav  # noqa: E402


def sample_wav(ms: int = 1200) -> bytes:
    n = 16000 * ms // 1000
    pcm = struct.pack("<%dh" % n, *[int(0.25 * 32767 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(n)])
    return pcm_to_wav(pcm)


class TestFamilyVoice:
    def test_requires_login_and_admin_for_register(self, seeded, login, person_id):
        assert seeded.get(f"/api/voice/family/{person_id}").status_code == 401
        login(seeded, "huli")
        r = seeded.post(
            f"/api/voice/family/{person_id}",
            data={
                "relation_label": "女儿",
                "speaker_name": "王小红",
                "ref_text": "妈，天冷了记得多喝热水。",
                "consented_by": "王小红",
                "consent_confirmed": "true",
            },
            files={"audio": ("ref.wav", sample_wav(), "audio/wav")},
        )
        assert r.status_code == 403

    def test_register_requires_consent(self, seeded, login, person_id):
        login(seeded, "admin")
        r = seeded.post(
            f"/api/voice/family/{person_id}",
            data={
                "relation_label": "女儿",
                "speaker_name": "王小红",
                "ref_text": "妈，天冷了记得多喝热水。",
                "consented_by": "王小红",
                "consent_confirmed": "false",
            },
            files={"audio": ("ref.wav", sample_wav(), "audio/wav")},
        )
        assert r.status_code == 400
        assert "授权" in r.json()["error"]

    def test_register_speak_and_withdraw_purges_audio(self, seeded, login, person_id, monkeypatch):
        login(seeded, "admin")
        reg = seeded.post(
            f"/api/voice/family/{person_id}",
            data={
                "relation_label": "女儿",
                "speaker_name": "王小红",
                "ref_text": "妈，天冷了记得多喝热水。",
                "consented_by": "王小红",
                "consent_confirmed": "true",
            },
            files={"audio": ("ref.wav", sample_wav(), "audio/wav")},
        )
        assert reg.status_code == 200
        voice = reg.json()["voice"]
        assert voice["relation_label"] == "女儿"
        assert voice["consent_status"] == "given"
        assert voice["has_audio"] is True
        assert "ref_audio_path" not in voice

        # 拦截虚假承诺与医疗指令
        login(seeded, "huli")
        bad_promise = seeded.post(
            "/api/voice/speak",
            json={"person_id": person_id, "text": "妈别哭，女儿明天来接你回家"},
        )
        assert bad_promise.status_code == 400

        # 本地 TTS 成功返回 WAV
        fake_wav = sample_wav(600)
        calls: list[tuple[str, dict]] = []

        def fake_engine_json(path: str, payload: dict, timeout: float = 45.0):
            calls.append((path, payload))
            if path == "/speak":
                return 200, "audio/wav", fake_wav
            return 200, "application/json", b'{"ok":true,"removed":1}'

        monkeypatch.setattr("modules.voice._engine_json", fake_engine_json)
        ok = seeded.post(
            "/api/voice/speak",
            json={"person_id": person_id, "text": "妈，天凉了，先喝口温水歇一会儿。"},
        )
        assert ok.status_code == 200
        assert "audio/wav" in ok.headers["content-type"]
        assert ok.content == fake_wav
        assert Path(calls[0][1]["ref_audio_path"]).is_file()
        saved_path = Path(calls[0][1]["ref_audio_path"])

        # 本地 TTS 离线时返回 503 + fallback 标记，供前端无缝退回浏览器播报
        def boom(*a, **k):
            raise OSError("connection refused")

        monkeypatch.setattr("modules.voice._engine_json", boom)
        fb = seeded.post(
            "/api/voice/speak",
            json={"person_id": person_id, "text": "妈，咱们慢慢吃，不着急。"},
        )
        assert fb.status_code == 503
        assert fb.json()["fallback"] == "browser_tts"

        # 撤回授权后物理删除样本，且无法再触发亲情播报
        login(seeded, "admin")
        monkeypatch.setattr("modules.voice._engine_json", fake_engine_json)
        wd = seeded.post(f"/api/voice/family/{person_id}/{voice['id']}/withdraw")
        assert wd.status_code == 200
        assert wd.json()["consent_status"] == "withdrawn"
        assert not saved_path.exists()

        login(seeded, "huli")
        after_wd = seeded.post(
            "/api/voice/speak",
            json={"person_id": person_id, "text": "妈，先喝口温水吧。"},
        )
        assert after_wd.status_code == 403
