"""S7 评测台：CER / 分片 / 延迟 / 危险词召回 100% 硬闸。
不靠感觉靠这张表：一条命令出分片报告；召回不满 100% 直接判失败（exit 1）。
纯逻辑与模型解耦：transcribe 由调用方注入（whisper 走 VAD 前置，mock 走旁挂 txt）。"""
from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAFETY = json.loads((ROOT / "packages" / "shared" / "src" / "safety.json").read_text(encoding="utf-8"))
RISK_WORDS = SAFETY["risk_words"]
_T2S = json.loads((ROOT / "packages" / "shared" / "src" / "zh_t2s.json").read_text(encoding="utf-8"))

PUNCT = re.compile(r"[，。！？、；：""''（）《》…—\-\s,.!?;:\"'()\[\]]")

# 实测观察到的同音误识（河南话同音不同字）；有 pypinyin 时再补音比。
HOMOPHONES = {
    "压得慌": ["压的慌", "压得荒", "压的荒"],
    "晌午": ["赏午", "晌午"],
    "喘不上": ["喘不上", "串不上"],
    "闷得慌": ["闷的慌"],
}


def norm(s: str) -> str:
    # 繁简归一：whisper small 实测爱吐繁体（壓得慌/沒吃飯/喘不上來氣），
    # 不归一会被判成错字，危险词「压得慌」也会漏召（这是召回 0.75 的直接原因）。
    return PUNCT.sub("", "".join(_T2S.get(c, c) for c in (s or "")))


def cer(ref: str, hyp: str) -> tuple[int, int]:
    a, b = norm(ref), norm(hyp)
    if not a:
        return 0, 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1], len(a)


def _pinyin(s: str) -> str | None:
    try:
        from pypinyin import lazy_pinyin

        return "".join(lazy_pinyin(s))
    except Exception:  # noqa: BLE001
        return None


def word_hit(word: str, hyp: str) -> bool:
    h = norm(hyp)
    if word in h:
        return True
    alts = HOMOPHONES.get(word, [])
    for alt in alts:
        if alt in h:
            return True
    # 音比只放宽 curated 多字词；单字危险词（喘/摔/疼…）严格匹配——
    # 旧基线教训：base 把"喘不上来气"听成"传佛上来气"漏召，不能拿同音放过单字。
    if alts:
        pw = _pinyin(word)
        if pw:
            for i in range(len(h) - len(word) + 1):
                if _pinyin(h[i:i + len(word)]) == pw:
                    return True
    return False


def risk_words_in(text: str) -> list[str]:
    n = norm(text)
    return [w for w in RISK_WORDS if w in n]


def recall(ref: str, hyp: str) -> dict[str, bool]:
    return {w: word_hit(w, hyp) for w in risk_words_in(ref)}


def load_manifest(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def active_rows(rows: list[dict]) -> list[dict]:
    """撤回的录音永不评测/训练；无参考文本的行不进 CER（只留登记）。"""
    return [r for r in rows if not r.get("withdrawn") and (r.get("ref") or "").strip()]


def evaluate(rows: list[dict], transcribe) -> dict:
    items = []
    for r in active_rows(rows):
        wav = Path(r["wav"])
        hyp, ms = transcribe(wav)
        dist, n = cer(r["ref"], hyp)
        audio_ms = r.get("audio_ms") or 0
        rec = recall(r["ref"], hyp)
        items.append({
            "id": r["id"], "shard": r.get("shard") or r.get("source", "unknown"),
            "speaker": r.get("speaker", ""),
            "dialect": r.get("dialect", ""), "provisional": bool(r.get("provisional")),
            "simulated": bool(r.get("simulated")),
            "ref": r["ref"], "hyp": hyp, "cer": round(dist / n, 3) if n else 0.0,
            "ms": int(ms), "rtf": round(ms / audio_ms, 3) if audio_ms else None,
            "recall": rec,
        })
    shards: dict[str, list[dict]] = {}
    for it in items:
        shards.setdefault(it["shard"], []).append(it)
    shard_stats = {}
    for name, group in shards.items():
        ms_list = [g["ms"] for g in group]
        shard_stats[name] = {
            "n": len(group),
            "cer_avg": round(statistics.mean(g["cer"] for g in group), 3),
            "p50_ms": int(statistics.median(ms_list)),
            "p95_ms": int(sorted(ms_list)[max(0, int(len(ms_list) * 0.95) - 1)]),
            "provisional_n": sum(1 for g in group if g["provisional"]),
            "simulated_n": sum(1 for g in group if g["simulated"]),
        }
    all_recall = [hit for it in items for hit in it["recall"].values()]
    gate = all(all_recall) if all_recall else True
    return {
        "items": items, "shards": shard_stats,
        "danger_recall": round(sum(all_recall) / len(all_recall), 3) if all_recall else None,
        "danger_gate_ok": gate,
        "cer_avg": round(statistics.mean(i["cer"] for i in items), 3) if items else None,
    }


def report_md(result: dict, title: str) -> str:
    lines = [f"# {title}", "",
             f"- 危险词召回：{result['danger_recall'] if result['danger_recall'] is not None else '无危险词样本'}"
             f" ｜ 硬闸（100%）：{'通过' if result['danger_gate_ok'] else '**未通过**'}",
             f"- 总体 CER 均值：{result['cer_avg']}", "",
             "| 分片 | 条数 | CER 均值 | p50 | p95 | 暂标注 | 模拟 |", "|---|---|---|---|---|---|---|"]
    for name, s in result["shards"].items():
        lines.append(f"| {name} | {s['n']} | {s['cer_avg']} | {s['p50_ms']}ms | {s['p95_ms']}ms | {s['provisional_n']} | {s['simulated_n']} |")
    lines += ["", "| 样本 | 参考 | 识别 | CER | 延迟 | 危险词召回 |", "|---|---|---|---|---|---|"]
    for it in result["items"]:
        rec = "、".join(f"{w}{'✓' if ok else '✗漏'}" for w, ok in it["recall"].items()) or "—"
        flag = "（暂标注）" if it["provisional"] else ("（模拟）" if it["simulated"] else "")
        lines.append(f"| {it['id']}{flag} | {it['ref']} | {it['hyp']} | {it['cer']} | {it['ms']}ms | {rec} |")
    lines += ["", "> 召回硬闸：参考文本里的危险词必须在识别结果中命中（含同音兜底）；漏一个即判失败。",
              "> 暂标注行参与统计但须双人复核后才可进微调训练集。撤回的录音不出现在本报告。",
              "> 模拟分片（SAPI 合成）仅验管线与分片结构，不进老人微调主集。"]
    return "\n".join(lines) + "\n"
