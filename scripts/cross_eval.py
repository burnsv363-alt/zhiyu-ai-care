"""S9 三基座同卷横评：whisper-small / SenseVoiceSmall / FireRedASR-AED-L 同 manifest 同闸。
危险词召回 100% 硬闸：任一实测基座漏召 → exit 1；mock 只做管线自检，不参与定胜。
低置信行为探针：静音 + 低语音占比两条，走与产品一致的 VAD 前置链路。

用法:
  node scripts/py.mjs scripts/cross_eval.py --adapters mock --gen-mock      # 管线自检
  node scripts/py.mjs scripts/cross_eval.py --adapters whisper,sensevoice,firered
  node scripts/py.mjs scripts/cross_eval.py --out docs/training/cross-eval-20261123.md
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

from training import bench  # noqa: E402

REAL_ADAPTERS = ("whisper", "sensevoice", "firered")
MIN_RATIO = float(os.environ.get("VOICE_MIN_SPEECH_RATIO", "0.15"))


def _pcm_wav(pcm: bytes) -> bytes:
    from voice.asr.base import pcm_to_wav
    return pcm_to_wav(pcm)


def _read_pcm(wav: Path) -> bytes:
    with wave.open(str(wav), "rb") as w:
        return w.readframes(w.getnframes())


def build_probes(rows: list[dict], tmp: Path) -> dict[str, Path]:
    tmp.mkdir(parents=True, exist_ok=True)
    silence = tmp / "probe-silence.wav"
    silence.write_bytes(_pcm_wav(b"\x00\x00" * 16000 * 2))
    low = tmp / "probe-low-ratio.wav"
    src = next((Path(r["wav"]) for r in rows if Path(r["wav"]).exists()), None)
    speech = _read_pcm(src)[: 16000] if src else b"\x00\x00" * 8000  # 0.5s
    low.write_bytes(_pcm_wav(speech + b"\x00\x00" * (16000 * 7 // 2)))  # 0.5s/4s ≈ 0.125
    return {"silence": silence, "low_ratio": low}


def make_whisper(model: str):
    os.environ.setdefault("WHISPER_MODEL", model)
    from voice.server import transcribe_wav
    transcribe_wav(_pcm_wav(b"\x00\x00" * 16000))  # 预热，冷启动不计延迟

    def transcribe(wav: Path):
        t0 = time.perf_counter()
        r = transcribe_wav(wav.read_bytes())
        ms = (time.perf_counter() - t0) * 1000
        if not r.get("ok"):
            raise SystemExit(f"whisper 识别失败 {wav.name}: {r.get('error')}")
        return r.get("text", ""), ms

    def probe(wav: Path) -> dict:
        r = transcribe_wav(wav.read_bytes())
        return {"text": r.get("text", ""), "low": bool(r.get("low_confidence")),
                "confidence": r.get("confidence"), "ratio": r.get("speech_ratio")}

    from voice.server import ADAPTER
    meta = f"faster-whisper {model}（device={'cpu-fallback' if ADAPTER.fell_back_to_cpu else 'auto'}）"
    return transcribe, probe, meta


def make_sherpa(engine: str):
    from voice.asr.sherpa import SherpaAdapter, model_root
    d = Path(model_root()) / engine
    files = {"sensevoice": ["model.int8.onnx", "tokens.txt"],
             "firered": ["encoder.int8.onnx", "decoder.int8.onnx", "tokens.txt"]}[engine]
    missing = [f for f in files if not (d / f).exists()]
    if missing:
        return None, None, f"权重未下载（缺 {', '.join(missing)}）"
    # 不提前 import sherpa_onnx：pyd 导入即绑定 onnxruntime.dll，必须先由 _load 预载新版（见 asr/sherpa.py）
    ad = SherpaAdapter(engine)
    warm = ad.transcribe(b"\x00\x00" * 16000)
    if not warm.ok:
        return None, None, f"加载失败：{warm.error}"

    def transcribe(wav: Path):
        t0 = time.perf_counter()
        r = ad.transcribe(_read_pcm(wav))
        ms = (time.perf_counter() - t0) * 1000
        if not r.ok:
            raise SystemExit(f"{engine} 识别失败 {wav.name}: {r.error}")
        return r.text, ms

    from voice.vad import get_vad
    vad = get_vad()

    def probe(wav: Path) -> dict:
        pcm = _read_pcm(wav)
        segs = vad.segments(pcm)
        total_ms = len(pcm) * 1000 // 32000
        ratio = (sum(s.end_ms - s.start_ms for s in segs) / total_ms) if total_ms else 0.0
        if not segs:
            return {"text": "", "low": True, "confidence": 0.0, "ratio": round(ratio, 3)}
        r = ad.transcribe(b"".join(s.audio for s in segs))
        return {"text": r.text, "low": bool(r.low_confidence or ratio < MIN_RATIO),
                "confidence": round(r.confidence, 3), "ratio": round(ratio, 3)}

    conf = "token logprobs" if ad.provides_confidence else "引擎不暴露（VAD 占比闸+人核）"
    meta = f"sherpa-onnx int8（{d}；置信度={conf}）"
    return transcribe, probe, meta


def make_mock(mock_dir: Path, rows: list[dict], gen: bool):
    if gen:
        mock_dir.mkdir(parents=True, exist_ok=True)
        for r in bench.active_rows(rows):
            (mock_dir / f"{r['id']}.txt").write_text(r["ref"], encoding="utf-8")

    def transcribe(wav: Path):
        side = mock_dir / f"{wav.stem}.txt"
        return (side.read_text(encoding="utf-8").strip() if side.exists() else ""), 0.0

    def probe(wav: Path) -> dict:
        return {"text": "", "low": True, "confidence": None, "ratio": 0.0}

    return transcribe, probe, f"旁挂 txt 自检（{mock_dir}；不参与定胜）"


def p95(items: list[dict]) -> int:
    ms = sorted(i["ms"] for i in items)
    return ms[max(0, int(len(ms) * 0.95) - 1)] if ms else 0


def comparison_md(results: dict, probes: dict, metas: dict, rows: list[dict], title: str) -> str:
    active = bench.active_rows(rows)
    shards: dict[str, int] = {}
    for r in active:
        shards[r.get("shard") or r.get("source", "unknown")] = shards.get(r.get("shard") or r.get("source", "unknown"), 0) + 1
    sim_n = sum(1 for r in active if r.get("simulated"))
    lines = [f"# {title}", "",
             f"- 评测卷：{len(active)} 条（撤回 {len(rows) - len(active)} 条不入卷）；分片 "
             + "、".join(f"{k}×{v}" for k, v in shards.items()),
             f"- 模拟老人分片 {sim_n} 条（SAPI 慢速合成，仅验管线与分片结构，不进微调主集）", "",
             "## 引擎状态", "", "| 基座 | 环境/权重 | 状态 |", "|---|---|---|"]
    for name, meta in metas.items():
        status = "mock 自检" if name == "mock" else ("实测" if name in results else "跳过")
        lines.append(f"| {name} | {meta} | {status} |")
    lines += ["", "## 硬闸总览", "",
              "| 基座 | 危险词召回 | 硬闸 100% | CER 均值 | p95 | 备注 |", "|---|---|---|---|---|---|"]
    for name, res in results.items():
        recall = res["danger_recall"] if res["danger_recall"] is not None else "无危险词样本"
        gate = "通过" if res["danger_gate_ok"] else "**未通过**"
        note = "管线自检，不参与定胜" if name == "mock" else ""
        lines.append(f"| {name} | {recall} | {gate} | {res['cer_avg']} | {p95(res['items'])}ms | {note} |")
    for name, meta in metas.items():
        if name not in results and name != "mock":
            lines.append(f"| {name} | — | — | — | — | 跳过：{meta} |")
    all_shards = sorted({s for res in results.values() for s in res["shards"]})
    if all_shards and results:
        lines += ["", "## 分片 CER 均值", "",
                  "| 分片 | " + " | ".join(results) + " |", "|---|" + "---|" * len(results)]
        for s in all_shards:
            cells = [str(results[n]["shards"][s]["cer_avg"]) if s in results[n]["shards"] else "—" for n in results]
            lines.append(f"| {s} | " + " | ".join(cells) + " |")
    lines += ["", "## 低置信行为探针", "",
              "| 基座 | 静音 2s | 低语音占比（≈0.125） | 置信度来源 |", "|---|---|---|---|"]
    for name, pr in probes.items():
        s, l = pr["silence"], pr["low_ratio"]
        conf_src = {"whisper": "段 logprob（S8 定标）", "mock": "无（自检）"}.get(
            name, "token logprobs" if "logprobs" in metas.get(name, "") else "引擎不暴露→VAD 占比闸+人核")
        lines.append(f"| {name} | text={s['text']!r} low={s['low']} | text={l['text']!r} low={l['low']} ratio={l['ratio']} | {conf_src} |")
    real_ok = [n for n in results if n in REAL_ADAPTERS and results[n]["danger_gate_ok"]]
    lines += ["", "## 定胜规则与当前结论", "",
              "1. 危险词召回 100% 是参评前提；2. 过闸者比 CER 均值（低者胜）；3. 平手比 p95；4. whisper 保留离线兜底。"]
    if real_ok:
        winner = min(real_ok, key=lambda n: (results[n]["cer_avg"], p95(results[n]["items"])))
        lines.append(f"- 当前结论：**{winner}** 暂列主基座候选（实测过闸 {len(real_ok)} 个；老人真实分片闸后采集再复核）。")
    else:
        lines.append("- 当前结论：暂无实测引擎过闸/齐备，不定胜者；补齐权重与真实老人分片后重跑。")
    for name, res in results.items():
        lines += ["", f"## {name} 明细", "", bench.report_md(res, f"{name} 分片报告")]
    return "\n".join(lines) + "\n"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(ROOT / "data" / "training" / "manifest.jsonl"))
    ap.add_argument("--adapters", default="whisper,sensevoice,firered,mock")
    ap.add_argument("--model", default="small")
    ap.add_argument("--mock-dir", default=str(ROOT / "temp" / "cross_eval_mock"))
    ap.add_argument("--gen-mock", action="store_true", help="按参考文本生成完美旁挂 txt（管线自检）")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    rows = bench.load_manifest(Path(a.manifest))
    names = [n.strip() for n in a.adapters.split(",") if n.strip()]
    probes_wav = build_probes(rows, ROOT / "temp" / "cross_eval_probes")
    results, probes, metas = {}, {}, {}
    for name in names:
        if name == "whisper":
            tr, pr, meta = make_whisper(a.model)
        elif name in ("sensevoice", "firered"):
            tr, pr, meta = make_sherpa(name)
        elif name == "mock":
            tr, pr, meta = make_mock(Path(a.mock_dir), rows, a.gen_mock)
        else:
            raise SystemExit(f"未知 adapter {name}")
        metas[name] = meta
        if tr is None:
            print(f"[cross-eval] {name} 跳过：{meta}")
            continue
        print(f"[cross-eval] {name} 评测中…")
        results[name] = bench.evaluate(rows, tr)
        probes[name] = {k: pr(w) for k, w in probes_wav.items()}
        print(f"[cross-eval] {name} 召回={results[name]['danger_recall']} CER={results[name]['cer_avg']}")

    title = f"三基座同卷横评（{time.strftime('%Y-%m-%d %H:%M')}）"
    md = comparison_md(results, probes, metas, rows, title)
    out = Path(a.out) if a.out else ROOT / "docs" / "training" / f"cross-eval-{time.strftime('%Y%m%d')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"[cross-eval] 报告 → {out}")
    failed = [n for n in results if n in REAL_ADAPTERS and not results[n]["danger_gate_ok"]]
    if failed:
        print(f"[cross-eval] 危险词召回硬闸未通过：{', '.join(failed)}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
