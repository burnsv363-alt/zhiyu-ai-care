"""使用 Gemini-TTS (gemini-2.5-flash-preview-tts) 批量合成「河南方言/老人慢速腔 + 养老护理场景」训练语料。

环境变量：
  GEMINI_API_KEY   必需（不落盘进代码）
  HTTPS_PROXY      若本机需代理，传入如 http://127.0.0.1:7892
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_AUDIO = ROOT / "data" / "training" / "audio" / "gemini-henan"
MANIFEST = ROOT / "data" / "training" / "gemini-henan-synth.jsonl"

VOICES = ("Kore", "Puck", "Charon", "Fenrir", "Aoede")
STYLES = (
    "Say in a slow, elderly Henan Chinese accent, only read the sentence:",
    "Say in a slightly hoarse elderly Henan Mandarin accent:",
    "Say naturally in a caregiver Henan Mandarin accent:",
)

# 覆盖高危词、拒食/不适/服药/压疮/翻身/想家等高频护理短句
CARE_SENTENCES = [
    "俺胸口压得慌，喘不上来气。",
    "我这腿疼得厉害，站起来怕摔。",
    "俺今儿个晌午没吃饭，饿得心里发慌。",
    "俺闺女儿啥时候来看我。",
    "被子太薄了，冻得脚凉。",
    "我想起来坐会儿，躺着腰疼。",
    "这药片太大了，咽不下去，不想吃。",
    "刚喝水呛着了，咳嗽得厉害。",
    "头晕得厉害，眼前发黑，想吐。",
    "身上屁股那块儿疼，好像磨破皮了。",
    "俺想回老家看看，不想在这儿待着。",
    "扶我上趟厕所吧，憋不住了。",
    "今黑儿冷得很，再加床被子吧。",
    "昨儿夜里没睡好，心口老是跳得慌。",
    "这饭太硬了，嚼不动，换点稀的吧。",
    "我这胳膊抬不起来，酸胀得很。",
    "降压药早上吃过没，我记不清了。",
    "肚子胀得难受，两天没解大便了。",
    "耳朵背，听不清你说的啥，大声点。",
    "眼睛花得厉害，看不清桌上的碗。",
    "刚才在床边滑了一下，幸亏扶住了。",
    "腿肿得穿不上鞋了，帮忙揉揉。",
    "嗓子干得冒烟，给倒杯温水喝。",
    "俺不吃降压药，吃了头晕。",
    "胸闷气短，帮我叫大夫来看看。",
    "身上发冷打哆嗦，是不是发烧了。",
    "翻个身吧，左半边压麻了。",
    "这菜太咸了，我高血压不能吃。",
    "手里拿不住勺子，手老是抖。",
    "外面下雪没，啥时候能出去晒晒太阳。",
]


def _collect_sentences(target_n: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in CARE_SENTENCES:
        if s not in seen:
            seen.add(s)
            out.append(s)
    csv_path = ROOT / "data" / "training" / "inbox" / "intent-draft.csv"
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                txt = (row.get("text") or row.get("utterance") or row.get("expression") or "").strip()
                if 4 <= len(txt) <= 40 and txt not in seen:
                    seen.add(txt)
                    out.append(txt)
                if len(out) >= target_n:
                    break
    return out[:target_n]


def _tts_one(key: str, text: str, voice: str, style: str, raw_pcm: Path, wav_out: Path) -> int:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent?key={key}"
    payload = {
        "contents": [{"parts": [{"text": f"{style} {text}"}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    data = json.loads(urllib.request.urlopen(req, timeout=30).read())
    c = data["candidates"][0]
    b64 = c["content"]["parts"][0]["inlineData"]["data"]
    raw_pcm.write_bytes(base64.b64decode(b64))
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(raw_pcm),
         "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", str(wav_out)],
        check=True,
    )
    raw_pcm.unlink(missing_ok=True)
    import wave
    with wave.open(str(wav_out), "rb") as w:
        return int(w.getnframes() * 1000 / w.getframerate())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=80)
    args = ap.parse_args()

    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise SystemExit("缺少 GEMINI_API_KEY 环境变量")

    OUT_AUDIO.mkdir(parents=True, exist_ok=True)
    existing: dict[str, dict] = {}
    if MANIFEST.exists():
        for l in MANIFEST.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                existing[r["id"]] = r

    sentences = _collect_sentences(args.count)
    rows: list[dict] = list(existing.values())
    now_str = datetime.now().astimezone().isoformat(timespec="seconds")

    for i, text in enumerate(sentences, 1):
        cid = f"gh{i:03d}"
        wav_out = OUT_AUDIO / f"{cid}.wav"
        if cid in existing and wav_out.exists():
            continue
        voice = VOICES[i % len(VOICES)]
        style = STYLES[i % len(STYLES)]
        raw_pcm = OUT_AUDIO / f"{cid}.pcm"
        for attempt in range(3):
            try:
                ms = _tts_one(key, text, voice, style, raw_pcm, wav_out)
                row = {
                    "id": cid, "wav": str(wav_out), "audio_ms": ms, "ref": text,
                    "provisional": False, "speaker": f"gemini-{voice}", "dialect": "henan",
                    "source": "gemini-tts", "simulated": True,
                    "consent_version": "synthetic", "signed_at": None,
                    "withdrawn": False, "registered_at": now_str,
                }
                rows.append(row)
                MANIFEST.write_text(
                    "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
                    encoding="utf-8",
                )
                print(f"[gemini-tts] {i}/{len(sentences)} ok ({ms}ms): {text[:24]}", flush=True)
                break
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    wait_s = 10 * (attempt + 1)
                    print(f"[gemini-tts] 429 限流，等待 {wait_s}s...", flush=True)
                    time.sleep(wait_s)
                    continue
                print(f"[gemini-tts] {cid} HTTP {e.code} 跳过", flush=True)
                break
            except Exception as e:
                print(f"[gemini-tts] {cid} 异常 {e}，重试...", flush=True)
                time.sleep(2)
        time.sleep(0.6)

    print(f"[gemini-tts] 完成，共 {len(rows)} 条合成样本 → {MANIFEST}", flush=True)


if __name__ == "__main__":
    main()
