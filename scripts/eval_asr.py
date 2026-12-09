"""S7 评测台 CLI：一条命令出分片报告；危险词召回不满 100% 退出码 1（硬闸）。
whisper 走 VAD 前置（与产品同链路）；mock 读旁挂 .txt 供离线测试。

用法:
  node scripts/py.mjs scripts/eval_asr.py --model small
  node scripts/py.mjs scripts/eval_asr.py --adapter mock --out docs/training/eval-mock.md
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

from training import bench  # noqa: E402


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(ROOT / "data" / "training" / "manifest.jsonl"))
    ap.add_argument("--adapter", default="whisper", choices=["whisper", "mock"])
    ap.add_argument("--model", default="small")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    rows = bench.load_manifest(Path(a.manifest))
    if a.adapter == "whisper":
        import os
        os.environ.setdefault("WHISPER_MODEL", a.model)
        from voice.asr.base import pcm_to_wav
        from voice.server import transcribe_wav
        # 预热加载模型（与产品启动预加载同纪律），冷启动不计入延迟基线
        transcribe_wav(pcm_to_wav(b"\x00\x00" * 16000))

        def transcribe(wav: Path):
            t0 = time.perf_counter()
            r = transcribe_wav(wav.read_bytes())
            ms = (time.perf_counter() - t0) * 1000
            if not r.get("ok"):
                raise SystemExit(f"识别失败 {wav.name}: {r.get('error')}")
            return r.get("text", ""), ms
    else:
        def transcribe(wav: Path):
            side = wav.with_suffix(".txt")
            return (side.read_text(encoding="utf-8").strip() if side.exists() else ""), 0.0

    result = bench.evaluate(rows, transcribe)
    title = f"ASR 评测 {a.adapter}/{a.model}（{time.strftime('%Y-%m-%d %H:%M')}）"
    md = bench.report_md(result, title)
    out = Path(a.out) if a.out else ROOT / "docs" / "training" / f"eval-{a.adapter}-{a.model}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"[eval] 报告 → {out}")
    if not result["danger_gate_ok"]:
        print("[eval] 危险词召回硬闸未通过（要求 100%）")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
