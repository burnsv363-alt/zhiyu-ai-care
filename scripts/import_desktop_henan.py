"""导入桌面真人河南话 .m4a 录音（文件名即原话），转为 16kHz 单声道 WAV 并切分训练/独立测试集。"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import wave
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SRC = Path(r"C:\Users\y'y'm\Desktop\新建文件夹")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _clean_ref(stem: str) -> str:
    # 去掉 Windows 重复文件名后缀如 (1)、(2) 以及注音括号如 （每天）
    s = re.sub(r"\(\d+\)\s*$", "", stem.strip())
    s = re.sub(r"（[^）]{1,4}）", "", s)
    return s.strip()


def _convert_dir(src_dir: Path, out_audio: Path, prefix: str, test_refs: set[str]) -> tuple[list[dict], int, int]:
    files = sorted(p for p in src_dir.iterdir() if p.suffix.lower() in (".m4a", ".wav", ".mp3"))
    if not files:
        raise SystemExit(f"未在 {src_dir} 找到音频文件")
    out_audio.mkdir(parents=True, exist_ok=True)
    items: list[dict] = []
    skipped = 0
    leaked = 0
    for idx, src in enumerate(files, 1):
        ref = _clean_ref(src.stem)
        if ref in test_refs:
            leaked += 1
            continue
        dst = out_audio / f"{prefix}_{idx:03d}.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
             "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", str(dst)],
            check=True,
        )
        with wave.open(str(dst), "rb") as w:
            ms = int(w.getnframes() * 1000 / w.getframerate())
        # Whisper 训练窗口最大 30 秒，超长录音不进训练集
        if ms < 500 or ms > 29_500:
            print(f"[import] 跳过超时长样本 ({ms}ms): {dst.name}")
            skipped += 1
            continue
        items.append({
            "id": f"{prefix}{idx:03d}",
            "wav": str(dst),
            "audio_ms": ms,
            "ref": ref,
            "provisional": False,
            "speaker": "user-collected",
            "dialect": "henan",
            "source": "henan-real",
            "consent_version": "team-demo",
            "signed_at": None,
            "withdrawn": False,
            "registered_at": _now(),
        })
    return items, skipped, leaked


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DEFAULT_SRC))
    ap.add_argument("--append-train", action="store_true", help="保留现有独立测试集，新增样本全部追加进训练集")
    ap.add_argument("--prefix", default="hr2")
    args = ap.parse_args()

    src_dir = Path(args.src)
    train_manifest = ROOT / "data" / "training" / "henan-real-train.jsonl"
    test_manifest = ROOT / "data" / "training" / "henan-real-test.jsonl"

    if args.append_train:
        test_rows = [json.loads(l) for l in test_manifest.read_text(encoding="utf-8").splitlines() if l.strip()] if test_manifest.exists() else []
        test_refs = {r["ref"] for r in test_rows}
        existing_train = [json.loads(l) for l in train_manifest.read_text(encoding="utf-8").splitlines() if l.strip()] if train_manifest.exists() else []
        existing_train = [r for r in existing_train if not str(r.get("id", "")).startswith(args.prefix)]
        out_audio = ROOT / "data" / "training" / "audio" / f"henan-real-{args.prefix}"
        new_items, skipped, leaked = _convert_dir(src_dir, out_audio, args.prefix, test_refs)
        merged = existing_train + new_items
        train_manifest.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in merged) + "\n", encoding="utf-8")
        print(f"[import] 追加 {src_dir}: 有效 {len(new_items)} 条（跳过时长 {skipped} 条，防泄漏跳过 {leaked} 条）→ 训练集共 {len(merged)} 条，测试集保持 {len(test_rows)} 条")
        return

    out_audio = ROOT / "data" / "training" / "audio" / "henan-real"
    items, skipped, _ = _convert_dir(src_dir, out_audio, "hr", set())
    n_test = min(15, max(1, len(items) // 3))
    test_rows = items[-n_test:]
    train_rows = items[:-n_test]
    train_manifest.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in train_rows) + "\n", encoding="utf-8")
    test_manifest.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in test_rows) + "\n", encoding="utf-8")
    print(f"[import] 已处理：有效 {len(items)} 条（跳过 {skipped} 条>29.5s）→ 训练 {len(train_rows)} 条，独立测试 {len(test_rows)} 条")


if __name__ == "__main__":
    main()
