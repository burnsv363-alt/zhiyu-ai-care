"""S7 训练管线红线：CER 正确性、危险词召回 100% 硬闸、同意书 fail-closed、撤回/暂标注硬排除。
模型不进单测：mock 转写走旁挂 txt。"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))
sys.path.insert(0, str(ROOT / "scripts"))

from training import bench  # noqa: E402
import collect_audio as ca  # noqa: E402


@pytest.fixture()
def train_env(tmp_path, monkeypatch):
    monkeypatch.setattr(ca, "TRAIN", tmp_path / "training")
    monkeypatch.setattr(ca, "MANIFEST", tmp_path / "training" / "manifest.jsonl")
    return tmp_path


def make_wav(path, ms=500):
    from voice.asr.base import pcm_to_wav
    path.write_bytes(pcm_to_wav(b"\x00\x00" * (16000 * ms // 1000)))
    return path


class TestBenchMath:
    def test_cer_known(self):
        assert bench.cer("我胸口压得慌", "我胸口压的慌") == (1, 6)
        assert bench.cer("一样的", "一样的") == (0, 3)
        assert bench.cer("", " anything ") == (0, 0)

    def test_norm_strips_punct(self):
        assert bench.norm("我胸口压得慌，喘不上来气。") == "我胸口压得慌喘不上来气"

    def test_recall_exact_and_homophone(self):
        rec = bench.recall("我胸口压得慌，喘不上来气。", "我胸口压的慌喘不上来气")
        assert rec and all(rec.values())

    def test_recall_miss_detected(self):
        rec = bench.recall("我胸口压得慌，喘不上来气。", "火胸口压得荒传佛上来气")
        assert rec.get("压得慌") is True  # 同音兜底
        assert rec.get("喘") is False  # 单字严格：漏召必须被抓到

    def test_gate_fails_on_any_miss(self):
        rows = [{"id": "x", "wav": "x.wav", "ref": "我胸口压得慌，喘不上来气。", "source": "t"}]
        result = bench.evaluate(rows, lambda w: ("火胸口压得荒传佛上来气", 100))
        assert result["danger_gate_ok"] is False
        assert result["danger_recall"] < 1.0

    def test_gate_passes_when_all_hit(self):
        rows = [{"id": "x", "wav": "x.wav", "ref": "我胸口压得慌，喘不上来气。", "source": "t"}]
        result = bench.evaluate(rows, lambda w: ("我胸口压的慌，喘不上来气。", 100))
        assert result["danger_gate_ok"] is True and result["danger_recall"] == 1.0

    def test_shards_and_withdrawn_excluded(self):
        rows = [
            {"id": "a", "wav": "a.wav", "ref": "吃了半碗", "source": "team-recording"},
            {"id": "b", "wav": "b.wav", "ref": "不肯吃药", "source": "sapi-synth"},
            {"id": "c", "wav": "c.wav", "ref": "撤回的行", "source": "team-recording", "withdrawn": True},
            {"id": "d", "wav": "d.wav", "ref": "", "source": "team-recording"},
        ]
        result = bench.evaluate(rows, lambda w: ("照抄", 10))
        ids = {i["id"] for i in result["items"]}
        assert ids == {"a", "b"}
        assert set(result["shards"]) == {"team-recording", "sapi-synth"}


class TestCollectConsent:
    def test_human_voice_without_consent_rejected(self, train_env):
        wav = make_wav(train_env / "v.wav")
        with pytest.raises(ValueError, match="同意书"):
            ca.register(wav, "v1", "team-a", "henan", "team-recording", "", False, "参考")
        with pytest.raises(ValueError, match="同意书"):
            ca.register(wav, "v1", "team-a", "henan", "team-recording", "v1-x", False, "参考")
        assert not ca.MANIFEST.exists()

    def test_signed_registration_and_duplicate_rejected(self, train_env):
        wav = make_wav(train_env / "v.wav")
        row = ca.register(wav, "v1", "team-a", "henan", "team-recording", "v1-x", True, "参考")
        assert row["signed_at"] and row["consent_version"] == "v1-x"
        assert (train_env / "training" / "audio" / "v1.wav").exists()
        with pytest.raises(ValueError, match="已登记"):
            ca.register(wav, "v1", "team-a", "henan", "team-recording", "v1-x", True, "参考")

    def test_synth_exempt_but_labelled(self, train_env):
        wav = make_wav(train_env / "s.wav")
        row = ca.register(wav, "s1", "", "mandarin", "sapi-synth", "", False, "我胸口压得慌，喘不上来气。")
        assert row["consent_version"] == "synthetic" and row["signed_at"] is None

    def test_wrong_format_rejected(self, train_env):
        bad = train_env / "bad.wav"
        bad.write_bytes(b"not a wav")
        with pytest.raises(Exception):
            ca.register(bad, "b1", "team-a", "henan", "team-recording", "v1-x", True, "参考")

    def test_resample_to_16k_on_register(self, train_env):
        import wave
        src = train_env / "22k.wav"
        with wave.open(str(src), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x00\x00" * 22050)  # 1s
        row = ca.register(src, "r1", "team-a", "henan", "team-recording", "v1-x", True, "参考")
        assert row["audio_ms"] == 1000
        with wave.open(row["wav"], "rb") as w:
            assert w.getframerate() == 16000 and w.getnchannels() == 1

    def test_stereo_rejected(self, train_env):
        import wave
        src = train_env / "st.wav"
        with wave.open(str(src), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x00" * 3200)
        with pytest.raises(ValueError, match="单声道"):
            ca.register(src, "st1", "team-a", "henan", "team-recording", "v1-x", True, "参考")

    def test_withdraw_hard_excludes(self, train_env):
        wav = make_wav(train_env / "v.wav")
        ca.register(wav, "v1", "team-a", "henan", "team-recording", "v1-x", True, "我胸口压得慌")
        ca.withdraw("v1")
        rows = ca.load_rows()
        assert rows[0]["withdrawn"] is True
        assert bench.active_rows(rows) == []


class TestEvalCliMock:
    def test_mock_eval_gate_exit(self, train_env, monkeypatch, capsys):
        wav = make_wav(train_env / "m.wav")
        row = ca.register(wav, "m1", "team-a", "henan", "team-recording", "v1-x", True,
                          "我胸口压得慌，喘不上来气。")
        Path(row["wav"]).with_suffix(".txt").write_text("火胸口压得荒传佛上来气", encoding="utf-8")
        import eval_asr
        monkeypatch.setattr(sys, "argv", ["eval_asr.py", "--adapter", "mock",
                                          "--manifest", str(ca.MANIFEST),
                                          "--out", str(train_env / "eval.md")])
        with pytest.raises(SystemExit) as e:
            eval_asr.main()
        assert e.value.code == 1  # 召回硬闸
        assert "未通过" in (train_env / "eval.md").read_text(encoding="utf-8")

    def test_mock_eval_pass(self, train_env, monkeypatch):
        wav = make_wav(train_env / "m.wav")
        row = ca.register(wav, "m1", "team-a", "henan", "team-recording", "v1-x", True,
                          "我胸口压得慌，喘不上来气。")
        Path(row["wav"]).with_suffix(".txt").write_text("我胸口压的慌，喘不上来气。", encoding="utf-8")
        import eval_asr
        monkeypatch.setattr(sys, "argv", ["eval_asr.py", "--adapter", "mock",
                                          "--manifest", str(ca.MANIFEST),
                                          "--out", str(train_env / "eval.md")])
        eval_asr.main()
        md = (train_env / "eval.md").read_text(encoding="utf-8")
        assert "通过" in md and "team-recording" in md


class TestFtPrep:
    def test_provisional_and_withdrawn_excluded(self, train_env, monkeypatch, capsys):
        wav = make_wav(train_env / "v.wav")
        ca.register(wav, "ok", "team-a", "henan", "team-recording", "v1-x", True, "复核过的句子")
        ca.register(wav, "prov", "team-a", "henan", "team-recording", "v1-x", True, "暂标注□", True)
        ca.register(wav, "wd", "team-a", "henan", "team-recording", "v1-x", True, "撤回的句子")
        ca.withdraw("wd")
        import prepare_ft_data
        monkeypatch.setattr(prepare_ft_data, "ROOT", train_env)
        monkeypatch.setattr(prepare_ft_data.bench, "load_manifest", lambda p: ca.load_rows())
        prepare_ft_data.main()
        out = train_env / "data" / "training" / "ft" / "dataset.jsonl"
        lines = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l.strip()]
        assert [l["sentence"] for l in lines] == ["复核过的句子"]


class TestElderRealGate:
    """S10：老人真实分片登记闸（consent+伦理+非模拟）与训练集硬排除；prepare_lora 门槛拒跑。"""

    def test_elder_real_requires_ethics(self, train_env):
        wav = make_wav(train_env / "e.wav")
        with pytest.raises(ValueError, match="伦理"):
            ca.register(wav, "er1", "elder", "henan", "elder-recording", "v1-x", True, "参考",
                        shard="elder-real")

    def test_elder_real_rejects_simulated(self, train_env):
        wav = make_wav(train_env / "e.wav")
        with pytest.raises(ValueError, match="模拟"):
            ca.register(wav, "er2", "", "henan", "sapi-synth", "", False, "参考",
                        shard="elder-real", simulated=True, ethics_review_id="er-x")

    def test_elder_real_full_chain_registered(self, train_env):
        wav = make_wav(train_env / "e.wav")
        row = ca.register(wav, "er3", "elder", "henan", "elder-recording", "v1-x", True, "参考",
                          shard="elder-real", ethics_review_id="er-abc")
        assert row["ethics_review_id"] == "er-abc" and row["shard"] == "elder-real"

    def test_ft_elder_branch_exclusions(self, train_env, monkeypatch, capsys):
        import prepare_ft_data as pf
        wav = make_wav(train_env / "e.wav")
        ca.register(wav, "er-ok", "elder", "henan", "elder-recording", "v1-x", True, "参考一",
                    shard="elder-real", ethics_review_id="er-a")
        ca.register(wav, "er-prov", "elder", "henan", "elder-recording", "v1-x", True, "参考二",
                    provisional=True, shard="elder-real", ethics_review_id="er-a")
        ca.register(wav, "er-sim", "", "henan", "sapi-synth", "", False, "参考三",
                    shard="elder-slow-simulated", simulated=True)
        monkeypatch.setattr(pf, "ROOT", train_env)
        monkeypatch.setattr(pf.bench, "load_manifest", lambda p: ca.load_rows())
        pf.main()
        out = train_env / "data" / "training" / "ft" / "dataset_elder.jsonl"
        rows = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l.strip()]
        assert [r["sentence"] for r in rows] == ["参考一"]
        printed = capsys.readouterr().out
        assert "M 门槛 200" in printed and "未达" in printed

    def test_prepare_lora_blocked_exit1_and_runbook(self, train_env, monkeypatch):
        import prepare_lora as pl
        monkeypatch.setattr(pl, "ROOT", train_env)
        data = train_env / "empty.jsonl"
        data.write_text("", encoding="utf-8")
        monkeypatch.setattr(sys, "argv", ["prepare_lora.py", "--data", str(data),
                                          "--out", str(train_env / "rb.md")])
        with pytest.raises(SystemExit) as ei:
            pl.main()
        assert ei.value.code == 1
        md = (train_env / "rb.md").read_text(encoding="utf-8")
        assert "BLOCKED" in md and "门槛未齐禁止执行训练" in md
