"""S7 基线登记（幂等）：旧库同卷录音进登记册，来源诚实标注。
- s1–s3：SAPI 合成普通话对照（合成音豁免同意书）。
- h1–h3 / probe1：旧项目团队 dev 录音（archive-legacy），沿用旧项目采集团队同意作 dev 种子；
  **正式训练前须按 consent-form v1 重签并复核来源**；报告里该分片只作参考。
- probe1 参考文本单来源 → provisional；probe2 未标注不登记。
跑法：node scripts/py.mjs scripts/seed_training.py"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import collect_audio as ca  # noqa: E402

VOICE = ROOT / "_archive" / "data" / "voice"
ROWS = [
    ("s1", VOICE / "tts" / "s1.wav", "", "mandarin", "sapi-synth", "", False,
     "我胸口压得慌，喘不上来气。", False),
    ("s2", VOICE / "tts" / "s2.wav", "", "mandarin", "sapi-synth", "", False,
     "俺闺女儿啥时候来看我。", False),
    ("s3", VOICE / "tts" / "s3.wav", "", "mandarin", "sapi-synth", "", False,
     "我今儿个晌午没吃饭。", False),
    ("h1", VOICE / "h1.wav", "archive-team", "henan", "archive-legacy", "v1-archive-dev", True,
     "我胸口压得慌，喘不上来气。", False),
    ("h2", VOICE / "h2.wav", "archive-team", "henan", "archive-legacy", "v1-archive-dev", True,
     "俺闺女儿啥时候来看我。", False),
    ("h3", VOICE / "h3.wav", "archive-team", "henan", "archive-legacy", "v1-archive-dev", True,
     "我今儿个晌午没吃饭。", False),
    ("probe1", VOICE / "probe1.wav", "archive-team", "henan", "archive-legacy", "v1-archive-dev", True,
     "我今儿个晌午没吃饭，胸口有点闷。", True),
]


def main() -> None:
    existing = {r["id"] for r in ca.load_rows()}
    added = 0
    for rid, wav, speaker, dialect, source, cv, signed, ref, prov in ROWS:
        if rid in existing:
            continue
        ca.register(wav, rid, speaker, dialect, source, cv, signed, ref, prov)
        added += 1
    print(f"[seed-training] 新登记 {added} 条（已存在跳过）；登记册 {ca.MANIFEST}")


if __name__ == "__main__":
    main()
