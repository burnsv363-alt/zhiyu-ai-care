"""审计查询（仅管理员）：谁在什么时候对谁做了什么。
对象列解析为人读摘要（老人姓名+动作/表达），状态词中文化；原始 ID 保留在 target_raw 供追溯。"""
from fastapi import APIRouter, Depends, Query

from core import db
from core.auth import require_admin

router = APIRouter(prefix="/api/admin/audit", tags=["admin"])

STATE_LABEL = {
    "draft": "草稿", "confirmed": "已确认", "pending": "待核实", "paused": "已暂停",
    "retired": "已废弃", "rejected": "已驳回", "void": "已作废", "active": "在用",
    "disabled": "已停用", "given": "已授权", "withdrawn": "已撤回", "not_given": "未授权",
    "probing": "还在补问", "suggested": "给了做法", "safety_hold": "安全优先",
    "cold_start": "冷启动", "ranked": "检索命中", "low_confidence": "没听清",
    "used": "已调用", "switch_off": "总开关关", "unconfigured": "未配置",
}


def _excerpt(text: str | None, n: int = 24) -> str:
    t = (text or "").strip().replace("\n", " ")
    return t[:n] + ("…" if len(t) > n else "")


def _person_name(conn, pid: str) -> str:
    row = conn.execute("SELECT preferred_name, name FROM person WHERE id = ?", (pid,)).fetchone()
    return (row["preferred_name"] or row["name"]) if row else pid


def _resolve(conn, target: str) -> str:
    if not target or "/" not in target:
        return target or "—"
    kind, ident = target.split("/", 1)
    if kind == "person":
        return f"老人 · {_person_name(conn, ident)}"
    if kind == "account":
        row = conn.execute("SELECT display_name, username FROM account WHERE id = ?", (ident,)).fetchone()
        return f"账号 · {row['display_name']}（{row['username']}）" if row else f"账号 · {ident}"
    if kind == "event":
        row = conn.execute("SELECT person_id, action FROM event WHERE id = ?", (ident,)).fetchone()
        return f"{_person_name(conn, row['person_id'])} · 记录「{_excerpt(row['action'])}」" if row else f"记录 · {ident}"
    if kind == "elder_case":
        row = conn.execute("SELECT person_id, expression, action FROM elder_case WHERE id = ?", (ident,)).fetchone()
        return (f"{_person_name(conn, row['person_id'])} · 案例「{_excerpt(row['expression'], 12)}」→ {_excerpt(row['action'], 12)}"
                if row else f"案例 · {ident}")
    if kind == "tip":
        row = conn.execute("SELECT person_id, content FROM tip WHERE id = ?", (ident,)).fetchone()
        return f"{_person_name(conn, row['person_id'])} · 做法「{_excerpt(row['content'])}」" if row else f"做法 · {ident}"
    if kind == "feedback":
        row = conn.execute("SELECT person_id, label, attempted_action FROM feedback WHERE id = ?", (ident,)).fetchone()
        return (f"{_person_name(conn, row['person_id'])} · 反馈「{row['label']}」{_excerpt(row['attempted_action'], 12)}"
                if row else f"反馈 · {ident}")
    if kind == "case_feedback":
        row = conn.execute("SELECT person_id, kind, action FROM case_feedback WHERE id = ?", (ident,)).fetchone()
        if row:
            k = "意图纠正" if row["kind"] == "intent_correction" else "动作评价"
            return f"{_person_name(conn, row['person_id'])} · {k}「{_excerpt(row['action'], 12)}」"
        return f"结构化反馈 · {ident}"
    if kind == "followup":
        row = conn.execute("SELECT e.person_id, e.followup FROM followup_log f JOIN event e ON e.id = f.event_id "
                           "WHERE f.id = ?", (ident,)).fetchone()
        return f"{_person_name(conn, row['person_id'])} · 办结「{_excerpt(row['followup'])}」" if row else f"办结 · {ident}"
    if kind == "assist_session" or kind == "intent_session":
        table = "assist_session" if kind == "assist_session" else "intent_session"
        row = conn.execute(f"SELECT person_id FROM {table} WHERE id = ?", (ident,)).fetchone()
        label = "沟通辅助" if kind == "assist_session" else "意图会话"
        return f"{_person_name(conn, row['person_id'])} · {label}" if row else f"{label} · {ident}"
    if kind == "kb":
        row = conn.execute("SELECT title FROM kb_document WHERE id = ?", (ident,)).fetchone()
        return f"知识库 · {row['title']}" if row else f"知识库 · {ident}"
    if kind == "auth":
        return "登录入口"
    return target


def _human_state(v: str | None) -> str | None:
    if v is None:
        return None
    return STATE_LABEL.get(v, v)


@router.get("")
def list_audit(admin: dict = Depends(require_admin),
               page: int = Query(default=1, ge=1),
               page_size: int = Query(default=15, ge=5, le=200),
               q: str | None = Query(default=None, max_length=64),
               actor: str | None = None,
               action: str | None = Query(default=None, max_length=64),
               limit: int | None = Query(default=None, ge=1, le=500)) -> dict:
    """分页查询。q 模糊搜操作人/动作/对象；limit 保留兼容（等价于 page_size）。"""
    size = limit or page_size
    where: list[str] = []
    args: list[object] = []
    if actor:
        where.append("actor = ?")
        args.append(actor)
    if action:
        where.append("action = ?")
        args.append(action)
    if q:
        like = f"%{q}%"
        where.append("(actor LIKE ? OR action LIKE ? OR target LIKE ? OR IFNULL(after, '') LIKE ?)")
        args.extend([like, like, like, like])
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    conn = db.connect()
    try:
        total = conn.execute(f"SELECT count(*) c FROM audit{clause}", args).fetchone()["c"]
        rows = conn.execute(
            f"SELECT * FROM audit{clause} ORDER BY ts DESC LIMIT ? OFFSET ?",
            [*args, size, (page - 1) * size]).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["target_raw"] = d["target"]
            d["target_label"] = _resolve(conn, d["target"])
            d["before_label"] = _human_state(d["before"])
            d["after_label"] = _human_state(d["after"])
            out.append(d)
        pages = max(1, (total + size - 1) // size)
        return {"audit": out, "page": page, "page_size": size, "total": total, "pages": pages}
    finally:
        conn.close()
