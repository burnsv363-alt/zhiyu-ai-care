"""S10 交互埋点统计：只聚合、无账号维度（红线：不作员工考核/评分/排名）。
数据源 = S8 已落库的结构化记录（intent_session/case_feedback/elder_case/event），不新增埋点表。
反馈时间取 case_feedback.confirmed_at（人核落库时刻）。"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query

from core import db
from core.auth import require_admin

router = APIRouter(prefix="/api/admin", tags=["usage"])

# 用户拍板 2026-11-23：一周真实交互 ≥30 条才达 S10 使用门槛
WEEK_TARGET_N = 30
# 用户拍板 2026-11-23（UX2）：分母 <5 不显示率，避免 n=1 造 100% 误导决策
MIN_RATE_N = 5
NOTE = ("仅机构/老人/类别维度的聚合统计，用于服务改进与案例库调优；不含任何账号维度计数，不作员工考核、评分或排名。"
        "操作人问责见「留痕」页（含操作人），两页口径不同、用途不同。")
DEFINITIONS = {
    "feedback_rate": "有结构化反馈的会话 ÷ 会话数（意图闭环反馈，不含观察路径标签）",
    "correction_rate": "意图纠正条数 ÷ 结构化反馈条数",
    "satisfied_rate": "动作评价中老人满意条数 ÷ 动作评价条数（观察路径「有帮助/无明显变化」标签不计入）",
    "low_confidence_rate": "低置信标记会话 ÷ 会话数；引擎不提供置信度时恒 0，另见置信度缺失数",
    "cold_start_rate": "冷启动会话 ÷ 会话数（无已确认案例或无相似表达）",
    "ranked_hit_rate": "检索命中且选中案例动作的会话 ÷ 检索命中会话；ranked=0 时显示 —（无命中可算）",
    "confirm_conversion": "窗口内新建案例中已确认条数 ÷ 新建条数",
}


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 3) if d >= MIN_RATE_N else None


def compute_stats(conn, days: int = 7) -> dict:
    cutoff = (datetime.now().astimezone() - timedelta(days=days)).isoformat(timespec="seconds")
    sessions = conn.execute(
        "SELECT id, person_id, state, low_confidence, confidence, category_id, selected_case_ids, created_at "
        "FROM intent_session WHERE created_at >= ?", (cutoff,)).fetchall()
    feedback = conn.execute(
        "SELECT session_id, kind, satisfied, guessed_category, actual_category "
        "FROM case_feedback WHERE confirmed_at >= ?", (cutoff,)).fetchall()
    records_n = conn.execute(
        "SELECT COUNT(*) AS n FROM event WHERE intent_id IS NOT NULL AND created_at >= ?",
        (cutoff,)).fetchone()["n"]

    s_n = len(sessions)
    fb_sessions = {f["session_id"] for f in feedback if f["session_id"]}
    fb_n = len(feedback)
    corr_n = sum(1 for f in feedback if f["kind"] == "intent_correction")
    evals = [f for f in feedback if f["kind"] == "action_eval"]
    sat_n = sum(1 for f in evals if f["satisfied"] == 1)
    low_n = sum(1 for s in sessions if s["low_confidence"])
    conf_missing_n = sum(1 for s in sessions if s["confidence"] is None)
    safety_n = sum(1 for s in sessions if s["state"] == "safety_hold")
    cold_n = sum(1 for s in sessions if s["state"] == "cold_start")
    ranked = [s for s in sessions if s["state"] == "ranked"]
    hit_n = sum(1 for s in ranked if s["selected_case_ids"] not in ("[]", ""))

    by_day: dict[str, dict] = {}
    for s in sessions:
        d = by_day.setdefault(s["created_at"][:10], {"day": s["created_at"][:10], "sessions": 0,
                                                    "feedback": 0, "low_confidence": 0, "safety_hold": 0})
        d["sessions"] += 1
        d["low_confidence"] += 1 if s["low_confidence"] else 0
        d["safety_hold"] += 1 if s["state"] == "safety_hold" else 0
    for f in feedback:
        row = conn.execute("SELECT created_at FROM intent_session WHERE id = ?",
                           (f["session_id"],)).fetchone() if f["session_id"] else None
        day = (row["created_at"][:10] if row else cutoff[:10])
        if day in by_day:
            by_day[day]["feedback"] += 1

    cats = {c["id"]: c["label"] for c in conn.execute("SELECT id, label FROM intent_category")}
    by_cat: dict[str, dict] = {}
    for s in sessions:
        key = s["category_id"] or "unselected"
        d = by_cat.setdefault(key, {"category_id": key, "label": cats.get(key, "未选类别"),
                                    "sessions": 0, "corrections": 0})
        d["sessions"] += 1
    for f in feedback:
        if f["kind"] == "intent_correction" and f["guessed_category"] in by_cat:
            by_cat[f["guessed_category"]]["corrections"] += 1

    by_person: dict[str, dict] = {}
    for s in sessions:
        d = by_person.setdefault(s["person_id"], {"person_id": s["person_id"], "sessions": 0,
                                                 "feedback_sessions": 0})
        d["sessions"] += 1
    for pid in by_person:
        row = conn.execute("SELECT preferred_name, name FROM person WHERE id = ?", (pid,)).fetchone()
        by_person[pid]["name"] = (row["preferred_name"] or row["name"]) if row else pid
        by_person[pid]["feedback_sessions"] = sum(
            1 for s in sessions if s["person_id"] == pid and s["id"] in fb_sessions)
        by_person[pid]["feedback_rate"] = _rate(by_person[pid]["feedback_sessions"],
                                               by_person[pid]["sessions"])

    created = conn.execute(
        "SELECT status FROM elder_case WHERE created_at >= ?", (cutoff,)).fetchall()
    lib = conn.execute("SELECT status, weight_real FROM elder_case").fetchall()
    library = {
        "confirmed": sum(1 for r in lib if r["status"] == "confirmed"),
        "draft": sum(1 for r in lib if r["status"] == "draft"),
        "retired": sum(1 for r in lib if r["status"] == "retired"),
        "zero_weight_confirmed": sum(1 for r in lib if r["status"] == "confirmed" and r["weight_real"] <= 0),
    }
    return {
        "window_days": days,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": NOTE,
        "min_rate_n": MIN_RATE_N,
        "definitions": DEFINITIONS,
        "days_with_data": len(by_day),
        "totals": {
            "confidence_missing": conf_missing_n,
            "sessions": s_n,
            "structured_records": records_n,
            "feedback": fb_n,
            "feedback_rate": _rate(len(fb_sessions & {s["id"] for s in sessions}), s_n),
            "intent_corrections": corr_n,
            "correction_rate": _rate(corr_n, fb_n),
            "action_evals": len(evals),
            "satisfied_rate": _rate(sat_n, len(evals)),
            "low_confidence": low_n,
            "low_confidence_rate": _rate(low_n, s_n),
            "safety_hold": safety_n,
            "cold_start": cold_n,
            "cold_start_rate": _rate(cold_n, s_n),
            "ranked": len(ranked),
            "ranked_hit": hit_n,
            "ranked_hit_rate": _rate(hit_n, len(ranked)),
            "cases_created": len(created),
            "cases_confirmed_of_created": sum(1 for r in created if r["status"] == "confirmed"),
            "confirm_conversion": _rate(sum(1 for r in created if r["status"] == "confirmed"), len(created)),
        },
        "by_day": sorted(by_day.values(), key=lambda d: d["day"]),
        "by_category": sorted(by_cat.values(), key=lambda d: -d["sessions"]),
        "by_person": sorted(by_person.values(), key=lambda d: -d["sessions"]),
        "library": library,
        "week_target": {"target_n": WEEK_TARGET_N, "sessions_in_window": s_n,
                        "met": (s_n >= WEEK_TARGET_N) if days == 7 else None},
    }


@router.get("/usage-stats")
def usage_stats(days: int = Query(default=7, ge=1, le=90),
                admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        return compute_stats(conn, days)
    finally:
        conn.close()
