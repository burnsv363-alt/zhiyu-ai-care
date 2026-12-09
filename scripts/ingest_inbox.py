"""将 data/training/inbox/ 下的原始录音批量转成 16kHz 单声道 PCM16 WAV，并生成训练/测试 manifest。

约定格式：
  data/training/inbox/texts.txt       （每行：文件名<TAB>原话，用于训练集）
  data/training/inbox/test/texts.txt  （每行：文件名<TAB>原话，用于独立测试集）

用法：
  node scripts/py.mjs scripts/ingest_inbox.py
"""
from __future__ import annotations

import json
import subprocess
import wave
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / "data" / "training" / "inbox"
AUDIO_OUT = ROOT / "data" / "training" / "audio"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _parse_texts(txt_path: Path) -> list[tuple[str, str]]:
    if not txt_path.exists():
        return []
    pairs: list[tuple[str, str]] = []
    for raw in txt_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "\t" in line:
            fname, ref = line.split("\t", 1)
        else:
            parts = line.split(None, 1)
            if len(parts) < 2:
                continue
            fname, ref = parts[0], parts[1]
        fname, ref = fname.strip(), ref.strip()
        if fname and ref:
            pairs.append((fname, ref))
    return pairs


def _to_16k_wav(src: Path, dst: Path) -> int:
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src), "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", str(dst),
    ]
    subprocess.run(cmd, check=True)
    with wave.open(str(dst), "rb") as w:
        return int(w.getnframes() * 1000 / w.getframerate())


def process_split(src_dir: Path, out_subdir: str, manifest_path: Path, prefix: str) -> int:
    pairs = _parse_texts(src_dir / "texts.txt")
    if not pairs:
        print(f"[ingest] 跳过 {src_dir}（未找到 texts.txt 或无有效标注行）")
        return 0
    rows: list[dict] = []
    skipped = 0
    for idx, (fname, ref) in enumerate(pairs, 1):
        src = src_dir / fname
        if not src.exists():
            # 容错：用户 texts.txt 可能没写扩展名
            matches = [p for p in src_dir.glob(f"{fname}.*") if p.suffix.lower() != ".txt"]
            src = matches[0] if matches else src
        if not src.exists():
            print(f"[ingest] 警告：找不到音频文件 {fname}，已跳过")
            skipped += 1
            continue
        stem = Path(fname).stem
        dst = AUDIO_OUT / out_subdir / f"{stem}.wav"
        ms = _to_16k_wav(src, dst)
        if ms < 400 or ms > 30_000:
            print(f"[ingest] 警告：{fname} 时长 {ms}ms 超出 0.4s-30s 范围，已跳过")
            skipped += 1
            continue
        rows.append({
            "id": f"{prefix}{idx:04d}",
            "wav": str(dst),
            "audio_ms": ms,
            "ref": ref,
            "provisional": False,
            "speaker": "team-simulated",
            "dialect": "henan",
            "source": "team-simulated",
            "consent_version": "team-simulated",
            "signed_at": None,
            "withdrawn": False,
            "registered_at": _now(),
        })
    manifest_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else ""),
        encoding="utf-8",
    )
    print(f"[ingest] {src_dir.name}: 成功入库 {len(rows)} 条，跳过 {skipped} 条 → {manifest_path}")
    return len(rows)


def main() -> None:
    n_train = process_split(INBOX, "inbox", ROOT / "data" / "training" / "inbox-manifest.jsonl", "tr")
    n_test = process_split(INBOX / "test", "test", ROOT / "data" / "training" / "test-manifest.jsonl", "te")
    print(f"[ingest] 完成：训练 {n_train} 条，独立测试 {n_test} 条")


if __name__ == "__main__":
    main()
