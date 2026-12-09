"""S10 案例结构/检索调优分析：只产出证据与提案，不改代码（提案须用户批准后才实施）。
指标：检索命中/分类别纠正矩阵/动作满意率/字段填充率/权重分布/零权案例/漏召回相似表达对。
漏召回挖掘：intent_correction 会话话语 vs 同老人 confirmed 案例表达 bigram 相似度≥阈值
且案例类别≠纠正后类别 → 变体/归一化候选清单（供人审，不自动改词表或检索）。

用法:
  node scripts/py.mjs scripts/case_analysis.py --db data/zhiyu.db
  node scripts/py.mjs scripts/case_analysis.py --db temp/s9e2e/zhiyu.db --out temp/case-analysis.md
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from modules.intent import _bigrams  # noqa: E402


def sim(query: str, expr: str) -> float:
    q, c = _bigrams(query), _bigrams(expr)
    return len(q & c) / max(1, len(q))


def pct(v) -> str:
    return "—" if v is None else f"{round(v * 100)}%"


def analyze(conn, threshold: float) -> dict:
    sessions = conn.execute("SELECT * FROM intent_session").fetchall()
    feedback = conn.execute("SELECT * FROM case_feedback").fetchall()
    cases = conn.execute("SELECT * FROM elder_case").fetchall()
    confirmed = [c for c in cases if c["status"] == "confirmed"]
    cats = {c["id"]: c["label"] for c in conn.execute("SELECT id, label FROM intent_category")}

    ranked = [s for s in sessions if s["state"] == "ranked"]
    hit = [s for s in ranked if s["selected_case_ids"] not in ("[]", "")]
    evals = [f for f in feedback if f["kind"] == "action_eval"]
    corr = [f for f in feedback if f["kind"] == "intent_correction"]

    corr_matrix: dict[str, dict] = {}
    for f in corr:
        g = f["guessed_category"] or "?"
        d = corr_matrix.setdefault(g, {"guessed": g, "label": cats.get(g, g), "n": 0, "actual": {}})
        d["n"] += 1
        a = f["actual_category"] or "?"
        d["actual"][a] = d["actual"].get(a, 0) + 1

    sat_by_cat: dict[str, dict] = {}
    for f in evals:
        row = conn.execute("SELECT category_id FROM intent_session WHERE id = ?",
                           (f["session_id"],)).fetchone() if f["session_id"] else None
        key = (row["category_id"] if row else None) or "unselected"
        d = sat_by_cat.setdefault(key, {"category": key, "label": cats.get(key, "未选类别"),
                                        "n": 0, "satisfied": 0})
        d["n"] += 1
        d["satisfied"] += 1 if f["satisfied"] == 1 else 0

    fill = {
        "intent_detail": sum(1 for c in confirmed if c["intent_detail"].strip()),
        "action": sum(1 for c in confirmed if c["action"].strip()),
        "outcome": sum(1 for c in confirmed if c["outcome"].strip()),
    }
    weights = {"zero": 0, "lt1": 0, "1to2": 0, "ge2": 0}
    for c in confirmed:
        w = c["weight_real"]
        weights["zero" if w <= 0 else "lt1" if w < 1 else "1to2" if w < 2 else "ge2"] += 1
    zero_cases = [{"case_id": c["id"], "expression": c["expression"],
                   "category": cats.get(c["intent_category"], c["intent_category"])}
                  for c in confirmed if c["weight_real"] <= 0]

    miss_pairs = []
    for f in corr:
        s = conn.execute("SELECT * FROM intent_session WHERE id = ?",
                         (f["session_id"],)).fetchone() if f["session_id"] else None
        if not s or not f["actual_category"]:
            continue
        for c in confirmed:
            if c["person_id"] != s["person_id"] or c["intent_category"] == f["actual_category"]:
                continue
            v = sim(s["transcript"], c["expression_norm"] or c["expression"])
            if v >= threshold:
                miss_pairs.append({
                    "session_transcript": s["transcript"], "case_expression": c["expression"],
                    "case_category": cats.get(c["intent_category"], c["intent_category"]),
                    "actual_category": cats.get(f["actual_category"], f["actual_category"]),
                    "sim": round(v, 3),
                })
    miss_pairs.sort(key=lambda p: -p["sim"])

    return {
        "sessions": len(sessions), "ranked": len(ranked), "ranked_hit": len(hit),
        "ranked_hit_rate": round(len(hit) / len(ranked), 3) if ranked else None,
        "cold_start": sum(1 for s in sessions if s["state"] == "cold_start"),
        "feedback": len(feedback), "corrections": len(corr), "evals": len(evals),
        "satisfied_rate": round(sum(1 for f in evals if f["satisfied"] == 1) / len(evals), 3) if evals else None,
        "corr_matrix": sorted(corr_matrix.values(), key=lambda d: -d["n"]),
        "sat_by_cat": sorted(sat_by_cat.values(), key=lambda d: -d["n"]),
        "confirmed_n": len(confirmed), "fill": fill, "weights": weights, "zero_cases": zero_cases,
        "miss_pairs": miss_pairs, "threshold": threshold,
    }


def proposals(a: dict) -> list[str]:
    out = []
    if a["miss_pairs"]:
        out.append(f"A. 表达变体列（migration 0005 elder_case.expression_variants）：检索取主表达+变体的最大相似度；"
                   f"证据={len(a['miss_pairs'])} 对高相似但类别错配（见下表，须人审逐条确认变体归属）。")
        out.append("B. curated 方言归一化映射（人工复核后入 _norm 前置映射表）：与 A 二选一或组合；"
                   "不自动扩词表、不动危险词召回闸。")
    if a["confirmed_n"] and a["fill"]["outcome"] / a["confirmed_n"] < 0.5:
        out.append("C. 确认入库卡增加「结果」轻提示（非强制表单）：outcome 填充率 "
                   f"{pct(a['fill']['outcome'] / a['confirmed_n'])}，结果缺失削弱后续检索与微调素材质量。")
    if a["ranked"] and (a["ranked_hit_rate"] or 0) < 0.5:
        out.append("D. 检索相似度下限闸：ranked 命中率 "
                   f"{pct(a['ranked_hit_rate'])}，弱匹配占候选会误导勾选；提案 sim<{0.3} 的候选标「弱匹配」或不入候选（须同卷复评）。")
    if a["weights"]["zero"]:
        out.append(f"E. 零权已确认案例 {a['weights']['zero']} 条：负例降权生效中；提案管理端可见「降权到 0」清单供人工废弃或恢复（不自动改状态）。")
    if not out:
        out.append("当前数据量下无足够证据支持结构改动；继续积累真实交互后复跑本分析。")
    return out


def report_md(a: dict, db_label: str) -> str:
    lines = [f"# 案例结构/检索调优分析（{time.strftime('%Y-%m-%d %H:%M')}）", "",
             f"- 数据库：{db_label}；会话 {a['sessions']}（ranked {a['ranked']}／冷启动 {a['cold_start']}）；"
             f"反馈 {a['feedback']}（纠正 {a['corrections']}／评价 {a['evals']}）；confirmed 案例 {a['confirmed_n']}",
             f"- 检索命中率 {pct(a['ranked_hit_rate'])}｜动作满意率 {pct(a['satisfied_rate'])}", "",
             "## 纠正矩阵（猜→实际）", "", "| 猜类别 | 次数 | 实际分布 |", "|---|---|---|"]
    for d in a["corr_matrix"]:
        dist = "、".join(f"{k}×{v}" for k, v in sorted(d["actual"].items(), key=lambda x: -x[1]))
        lines.append(f"| {d['label']} | {d['n']} | {dist} |")
    lines += ["", "## 分类别动作满意率", "", "| 类别 | 评价数 | 满意率 |", "|---|---|---|"]
    for d in a["sat_by_cat"]:
        lines.append(f"| {d['label']} | {d['n']} | {pct(d['satisfied'] / d['n'] if d['n'] else None)} |")
    f = a["fill"]
    n = max(1, a["confirmed_n"])
    lines += ["", "## confirmed 案例字段填充率", "",
              f"- intent_detail {pct(f['intent_detail'] / n)}｜action {pct(f['action'] / n)}｜outcome {pct(f['outcome'] / n)}",
              "", "## 权重分布（confirmed）", "",
              f"- 0：{a['weights']['zero']}｜(0,1)：{a['weights']['lt1']}｜[1,2)：{a['weights']['1to2']}｜≥2：{a['weights']['ge2']}"]
    if a["zero_cases"]:
        lines += ["", "| 零权案例 | 表达 | 类别 |", "|---|---|---|"]
        for z in a["zero_cases"]:
            lines.append(f"| {z['case_id']} | {z['expression']} | {z['category']} |")
    lines += ["", f"## 漏召回候选对（bigram sim ≥ {a['threshold']} 且类别错配；供人审）", "",
              "| 会话话语 | 案例表达 | 案例类别 | 纠正后类别 | sim |", "|---|---|---|---|---|"]
    for p in a["miss_pairs"]:
        lines.append(f"| {p['session_transcript']} | {p['case_expression']} | {p['case_category']} | {p['actual_category']} | {p['sim']} |")
    if not a["miss_pairs"]:
        lines.append("| （无） | | | | |")
    lines += ["", "## 调优提案（待用户批准后才实施；本脚本不改代码）", ""]
    lines += [f"- {p}" for p in proposals(a)]
    lines += ["", "> 红线不变：危险词召回 100% 硬闸、人审才升格、不自动改建议内容；任何检索改动须同卷复评+全红线测试绿。"]
    return "\n".join(lines) + "\n"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data" / "zhiyu.db"))
    ap.add_argument("--sim-threshold", type=float, default=0.5)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    conn = sqlite3.connect(a.db)
    conn.row_factory = sqlite3.Row
    try:
        result = analyze(conn, a.sim_threshold)
    finally:
        conn.close()
    md = report_md(result, a.db)
    out = Path(a.out) if a.out else ROOT / "docs" / "training" / f"case-analysis-{time.strftime('%Y%m%d')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"[case-analysis] 报告 → {out}")


if __name__ == "__main__":
    main()
