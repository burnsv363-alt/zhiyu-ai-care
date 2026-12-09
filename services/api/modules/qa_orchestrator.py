"""B.2 受限编排器：最多 2 轮、仅 3 个只读工具（查知识库 / 查老人档案 / 查交班记录），每步落 audit。

设计原则：
- 只读、可审计、确定性优先（离线/无 LLM 时同样可规划与执行）；
- 不做代码沙箱、不做 MCP 网关、不改库、不跨越原有身份/联网/注入/出处红线。
"""
from __future__ import annotations

import json
import re
from typing import Callable

from core.audit import audit

MAX_ORCHESTRATION_TURNS = 2

PROFILE_HINTS = ("档案", "忌口", "过敏", "吞咽", "饮食", "行动", "照护等级", "沟通", "病史", "背景", "怎么哄", "做法")
HANDOVER_HINTS = ("交班", "交接", "跟进", "待办", "最近", "记录", "异常", "汇报", "未办")

# 二次检索拆词：当整句（含人名/助词/口语）首轮未命中时，提取核心护理关键词再试一次
_FILLER_RE = re.compile(r"(请问|帮我|查一下|结合|他的|她的|档案|既往经验|最近|今天|怎么|什么|哪些|可以|能不能|应该|的|了|吗|呢|啊)")


def _redact_query(question: str, terms: list[str], redact_fn: Callable[[str, list[str]], str]) -> str:
    q = redact_fn(question, terms)
    # 去掉脱敏占位符，避免破坏向量相似度
    q = re.sub(r"\[(?:姓名|床位|电话)\]", "", q)
    q = re.sub(r"(王阿姨|张阿姨|张老师|李叔|李师傅)", "", q)
    return q.strip(" ，。？！、：:") or question


def _extract_focus_query(clean_q: str) -> str:
    stripped = _FILLER_RE.sub(" ", clean_q)
    tokens = [t.strip() for t in re.split(r"[\s，。？！、；：]+", stripped) if len(t.strip()) >= 2]
    return " ".join(tokens[:4]) if tokens else ""


def tool_lookup_person_profile(conn, person_id: str) -> dict | None:
    """只读工具 1：查询老人照护档案、已确认做法与已验证案例。"""
    p = conn.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
    if p is None:
        return None
    name = p["preferred_name"] or p["name"]
    facts: list[str] = []
    for col, label in (
        ("care_level", "照护等级"),
        ("mobility", "行动能力"),
        ("diet_texture", "饮食性状"),
        ("dysphagia", "吞咽困难"),
        ("diet_taboo", "饮食禁忌"),
        ("allergies", "过敏与禁忌"),
        ("communication", "沟通偏好"),
    ):
        if p[col]:
            facts.append(f"{label}：{p[col]}")
    try:
        hist = [x for x in json.loads(p["history_tags"] or "[]") if x]
    except (TypeError, ValueError):
        hist = []
    if hist:
        facts.append("既往病史：" + "、".join(hist))
    tips = [
        dict(r)
        for r in conn.execute(
            "SELECT content, conditions, exclusions FROM tip WHERE person_id = ? "
            "AND status = 'confirmed' ORDER BY updated_at DESC LIMIT 5",
            (person_id,),
        ).fetchall()
    ]
    cases = [
        dict(r)
        for r in conn.execute(
            "SELECT expression, action, outcome FROM elder_case WHERE person_id = ? "
            "AND status = 'confirmed' ORDER BY confirmed_at DESC LIMIT 5",
            (person_id,),
        ).fetchall()
    ]
    return {"person_id": person_id, "name": name, "facts": facts, "tips": tips, "cases": cases}


def tool_lookup_handover(conn, person_id: str) -> dict | None:
    """只读工具 2：查询老人未办结的交班跟进与最近已确认记录。"""
    p = conn.execute("SELECT name, preferred_name FROM person WHERE id = ?", (person_id,)).fetchone()
    if p is None:
        return None
    followups = conn.execute(
        "SELECT e.id, e.ts, e.kind, e.action, e.followup, e.followup_due, e.followup_escalated, "
        "hc.claimed_by "
        "FROM event e "
        "LEFT JOIN handover_claim hc ON hc.event_id = e.id "
        "LEFT JOIN followup_log fl ON fl.event_id = e.id "
        "WHERE e.person_id = ? AND e.status = 'confirmed' "
        "AND e.followup IS NOT NULL AND e.followup <> '' AND fl.id IS NULL "
        "ORDER BY e.ts DESC LIMIT 5",
        (person_id,),
    ).fetchall()
    recent = conn.execute(
        "SELECT ts, kind, action, followup FROM event "
        "WHERE person_id = ? AND status = 'confirmed' ORDER BY ts DESC LIMIT 5",
        (person_id,),
    ).fetchall()
    return {
        "person_id": person_id,
        "name": p["preferred_name"] or p["name"],
        "open_followups": [dict(r) for r in followups],
        "recent_events": [dict(r) for r in recent],
    }


def run_orchestrated(
    conn,
    *,
    question: str,
    person_id: str | None,
    domain: str,
    identity: bool,
    terms: list[str],
    account: dict,
    search_kb_fn: Callable[[str, bool], tuple[list[tuple[float, dict]], float | None]],
    redact_fn: Callable[[str, list[str]], str],
) -> dict:
    """两轮受限编排：
    Turn 1: 按问句意图并行/顺序调用所需只读工具（search_kb + 可选 lookup_person_profile / lookup_handover）。
    Turn 2: 若 KB 未命中且存在可提炼关键词/档案延伸词，补查 1 次 search_kb（绝不超过 2 轮）。
    每步调用均写入 audit（action='qa_tool'），不落隐私原文。
    """
    tools_used: list[dict] = []
    actor = account["username"]
    role = account.get("role", "caregiver")

    def _log_tool(turn: int, name: str, summary: dict) -> None:
        tools_used.append({"turn": turn, "tool": name, **summary})
        audit(
            conn,
            actor,
            role,
            "qa_tool",
            f"tool/{name}",
            None,
            json.dumps({"turn": turn, **summary}, ensure_ascii=False),
        )

    clean_q = _redact_query(question, terms, redact_fn) if person_id else question
    hits, top_score = search_kb_fn(clean_q, False)
    _log_tool(1, "search_kb", {"hits_n": len(hits), "top_score": top_score})

    profile_data: dict | None = None
    handover_data: dict | None = None

    if person_id:
        want_profile = any(k in question for k in PROFILE_HINTS) or not hits
        want_handover = any(k in question for k in HANDOVER_HINTS)
        if want_profile:
            profile_data = tool_lookup_person_profile(conn, person_id)
            _log_tool(
                1,
                "lookup_person_profile",
                {"person_id": person_id, "found": profile_data is not None},
            )
        if want_handover:
            handover_data = tool_lookup_handover(conn, person_id)
            _log_tool(
                1,
                "lookup_handover",
                {
                    "person_id": person_id,
                    "open_n": len(handover_data["open_followups"]) if handover_data else 0,
                    "recent_n": len(handover_data["recent_events"]) if handover_data else 0,
                },
            )

    # Turn 2（最多 2 轮）：仅在非「无档案身份问句」时，用严格关键词闸补查 1 次知识库，避免泛化误命中
    if not hits and not (identity and not person_id):
        focus = _extract_focus_query(clean_q)
        if focus and focus != clean_q:
            hits2, top2 = search_kb_fn(focus, True)
            _log_tool(2, "search_kb", {"refined": True, "hits_n": len(hits2), "top_score": top2})
            if hits2:
                hits = hits2
            if top2 is not None and (top_score is None or top2 > top_score):
                top_score = top2
        if person_id and profile_data is None and not hits:
            profile_data = tool_lookup_person_profile(conn, person_id)
            _log_tool(
                2,
                "lookup_person_profile",
                {"person_id": person_id, "found": profile_data is not None},
            )

    return {
        "hits": hits,
        "top_score": top_score,
        "profile_data": profile_data,
        "handover_data": handover_data,
        "tools_used": tools_used,
    }


def format_tool_context(profile_data: dict | None, handover_data: dict | None) -> str:
    """将只读工具查回的老人档案与交班情况拼成可读段落（本地拼装，不进云端隐私）。"""
    parts: list[str] = []
    if profile_data:
        name = profile_data["name"]
        facts = profile_data["facts"]
        lines = [f"【{name} 照护档案要点】"]
        lines.append("；".join(facts) if facts else "档案暂无特别禁忌或照护备注。")
        for t in profile_data["tips"]:
            lines.append(f"· 已确认做法：{t['content']}")
        for c in profile_data["cases"]:
            lines.append(f"· 已验证案例：「{c['expression']}」→ {c['action']}（{c['outcome'] or '结果未记'}）")
        parts.append("\n".join(lines))
    if handover_data:
        name = handover_data["name"]
        lines = [f"【{name} 交班与近期记录】"]
        if handover_data["open_followups"]:
            for f in handover_data["open_followups"]:
                due = f"（截止 {f['followup_due']}）" if f.get("followup_due") else ""
                claim = f"已认领：{f['claimed_by']}" if f.get("claimed_by") else "未认领"
                lines.append(f"· 待跟进：{f['followup']}{due} · {claim}")
        else:
            lines.append("· 当前没有未办结的跟进事项。")
        if handover_data["recent_events"]:
            for e in handover_data["recent_events"][:3]:
                lines.append(f"· 近期记录（{str(e['ts'])[:16]}）：{e['action']}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)
