"""S10 一周使用报告：读指定库的聚合统计 → markdown（含 N=30 达标判定）。
只聚合、无账号维度（非员工考核）。默认读正式开发库；测试/演练用 --db 指临时库。

用法:
  node scripts/py.mjs scripts/usage_report.py --days 7
  node scripts/py.mjs scripts/usage_report.py --db temp/s9e2e/zhiyu.db --out temp/usage.md
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from modules.usage import compute_stats  # noqa: E402


def pct(v) -> str:
    return "—" if v is None else f"{round(v * 100)}%"


def report_md(s: dict, db_label: str) -> str:
    t = s["totals"]
    wt = s["week_target"]
    lines = [f"# 一周使用报告（{time.strftime('%Y-%m-%d %H:%M')}，窗口 {s['window_days']} 天）", "",
             f"- 数据库：{db_label}",
             f"- 真实交互门槛：≥{wt['target_n']} 条 → "
             + ("**达标**" if wt["met"] else "**未达标**" if wt["met"] is False else "不适用（非 7 天窗口）")
             + f"（窗口内会话 {wt['sessions_in_window']} 条）",
             f"- 反馈率 {pct(t['feedback_rate'])}（{t['feedback']} 条反馈）｜ 意图纠正率 {pct(t['correction_rate'])}｜ 动作满意率 {pct(t['satisfied_rate'])}",
             f"- 低置信占比 {pct(t['low_confidence_rate'])}｜ 安全门禁 {t['safety_hold']} 次｜ 冷启动占比 {pct(t['cold_start_rate'])}",
             f"- 检索命中率 {pct(t['ranked_hit_rate'])}（ranked {t['ranked']} 会话中勾选案例 {t['ranked_hit']}）｜ 草稿→确认 {pct(t['confirm_conversion'])}",
             f"- 结构化记录 {t['structured_records']} 条", "",
             "> " + s["note"], "",
             "## 按日", "", "| 日期 | 会话 | 反馈 | 低置信 | 安全门禁 |", "|---|---|---|---|---|"]
    for d in s["by_day"]:
        lines.append(f"| {d['day']} | {d['sessions']} | {d['feedback']} | {d['low_confidence']} | {d['safety_hold']} |")
    lines += ["", "## 按意图类别", "", "| 类别 | 会话 | 被纠正 |", "|---|---|---|"]
    for c in s["by_category"]:
        lines.append(f"| {c['label']} | {c['sessions']} | {c['corrections']} |")
    lines += ["", "## 按老人", "", "| 老人 | 会话 | 有反馈会话 | 反馈率 |", "|---|---|---|---|"]
    for p in s["by_person"]:
        lines.append(f"| {p['name']} | {p['sessions']} | {p['feedback_sessions']} | {pct(p['feedback_rate'])} |")
    lib = s["library"]
    lines += ["", "## 案例库快照", "",
              f"- 已确认 {lib['confirmed']} · 草稿 {lib['draft']} · 已废弃 {lib['retired']}"
              f" · 降权到 0 的已确认 {lib['zero_weight_confirmed']}", "",
              "> 本报告仅用于服务改进与案例库调优；不含账号维度，不作员工考核、评分或排名。",
              "> 未达 N 门槛时 S10 使用验收不通过；模拟/沙箱数据不计入真实使用（沙箱独立库）。"]
    return "\n".join(lines) + "\n"


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--db", default=str(ROOT / "data" / "zhiyu.db"))
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    conn = sqlite3.connect(a.db)
    conn.row_factory = sqlite3.Row
    try:
        s = compute_stats(conn, a.days)
    finally:
        conn.close()
    md = report_md(s, a.db)
    out = Path(a.out) if a.out else ROOT / "docs" / "training" / f"usage-week-{time.strftime('%Y%m%d')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"[usage] 报告 → {out}")


if __name__ == "__main__":
    main()
