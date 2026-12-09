"""S7 采集登记：录音进训练集前必须过知情同意硬闸。
人声录音：--signed + --consent-version 缺一不可（fail-closed）；合成音豁免但须标 source=sapi-synth。
撤回：--withdraw <id> 标记后永不评测/训练。登记幂等：同 id 拒绝重复。

用法:
  node scripts/py.mjs scripts/collect_audio.py --wav 路径 --id h1 --speaker team-a \
      --dialect henan --source team-recording --consent-version v1-20261122 --signed --ref "参考文本"
  node scripts/py.mjs scripts/collect_audio.py --withdraw h1
"""
from __future__ import annotations

import argparse
import json
import sys
import wave
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "data" / "training"
MANIFEST = TRAIN / "manifest.jsonl"
SYNTH_SOURCES = {"sapi-synth"}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_rows() -> list[dict]:
    if not MANIFEST.exists():
        return []
    return [json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines() if l.strip()]


def save_rows(rows: list[dict]) -> None:
    TRAIN.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def read_pcm16_mono(wav: Path) -> tuple[bytes, int]:
    """单声道 PCM16 任意采样率 → 统一 16k（audioop 重采样）；立体声/非 PCM16 拒收。"""
    import audioop
    with wave.open(str(wav), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError("训练录音需为单声道 PCM16 WAV（采集规范见 annotation-spec）")
        rate = w.getframerate()
        frames = w.readframes(w.getnframes())
    if rate != 16000:
        frames, _ = audioop.ratecv(frames, 2, 1, rate, 16000, None)
    return frames, len(frames) // 2 * 1000 // 16000


def write_wav(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)


def register(wav: Path, rid: str, speaker: str, dialect: str, source: str,
             consent_version: str, signed: bool, ref: str, provisional: bool = False,
             shard: str = "", simulated: bool = False, ethics_review_id: str = "") -> dict:
    rows = load_rows()
    if any(r["id"] == rid for r in rows):
        raise ValueError(f"编号 {rid} 已登记，不重复入库")
    if source not in SYNTH_SOURCES:
        if not signed or not consent_version:
            raise ValueError("人声录音必须签知情同意书并登记同意书版本（--signed --consent-version），否则拒绝入库")
    if shard.startswith("elder-real"):
        if simulated:
            raise ValueError("模拟音频不得登记为老人真实分片（elder-real）；请用 elder-*-simulated 分片")
        if not ethics_review_id:
            raise ValueError("老人真实录音须绑定伦理审查记录 id（--ethics-review-id），否则拒绝入库")
    pcm, ms = read_pcm16_mono(wav)
    TRAIN.joinpath("audio").mkdir(parents=True, exist_ok=True)
    dst = TRAIN / "audio" / f"{rid}.wav"
    write_wav(dst, pcm)
    row = {"id": rid, "wav": str(dst), "audio_ms": ms, "ref": ref, "provisional": provisional,
           "speaker": speaker, "dialect": dialect, "source": source,
           "shard": shard, "simulated": simulated, "ethics_review_id": ethics_review_id or None,
           "consent_version": consent_version if source not in SYNTH_SOURCES else "synthetic",
           "signed_at": now() if signed else None, "withdrawn": False, "registered_at": now()}
    rows.append(row)
    save_rows(rows)
    return row


def withdraw(rid: str) -> dict:
    rows = load_rows()
    for r in rows:
        if r["id"] == rid:
            r["withdrawn"] = True
            r["withdrawn_at"] = now()
            save_rows(rows)
            return r
    raise ValueError(f"编号 {rid} 不在登记册")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav")
    ap.add_argument("--id")
    ap.add_argument("--speaker", default="")
    ap.add_argument("--dialect", default="")
    ap.add_argument("--source", default="team-recording")
    ap.add_argument("--consent-version", default="")
    ap.add_argument("--signed", action="store_true")
    ap.add_argument("--ref", default="")
    ap.add_argument("--provisional", action="store_true")
    ap.add_argument("--shard", default="")
    ap.add_argument("--simulated", action="store_true")
    ap.add_argument("--ethics-review-id", default="")
    ap.add_argument("--withdraw")
    a = ap.parse_args()
    if a.withdraw:
        r = withdraw(a.withdraw)
        print(f"[collect] 已撤回 {r['id']}：不再评测/训练")
        return
    if not a.wav or not a.id:
        raise SystemExit("登记需要 --wav 与 --id（或 --withdraw <id>）")
    r = register(Path(a.wav), a.id, a.speaker, a.dialect, a.source,
                 a.consent_version, a.signed, a.ref, a.provisional,
                 shard=a.shard, simulated=a.simulated, ethics_review_id=a.ethics_review_id)
    print(f"[collect] 登记 {r['id']}（{r['audio_ms']}ms，同意书 {r['consent_version']}）")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "services"))
    main()
