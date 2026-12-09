"""经验治理：提示的提出 / 人工复核 / 暂停 / 明确恢复 / 版本留痕。
红线：人审才升格；复核必须带适用与排除条件；提示变化后旧复核失效（乐观并发）。"""
import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from core import db
from core.audit import audit, new_id, now
from core.auth import get_account, require_admin, require_password_changed

router = APIRouter(prefix="/api", tags=["knowledge"])


class TipCreateReq(BaseModel):
    person_id: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=500)
    source: str = Field(min_length=1, max_length=100)
    source_feedback_id: str | None = None
    conditions: str = Field(default="", max_length=500)
    exclusions: str = Field(default="", max_length=500)


class ReviewReq(BaseModel):
    status: str = Field(pattern=r"^(confirmed|paused)$")
    reviewed: bool
    source_updated_at: str = Field(min_length=1, max_length=64)
    conditions: str = Field(default="", max_length=500)
    exclusions: str = Field(default="", max_length=500)
    restore: bool = False
    note: str = Field(default="", max_length=200)


def _public(row, review=None) -> dict:
    return {"tip_id": row["id"], "person_id": row["person_id"], "content": row["content"],
            "source": row["source"], "source_feedback_id": row["source_feedback_id"],
            "conditions": row["conditions"], "exclusions": row["exclusions"],
            "status": row["status"], "created_by": row["created_by"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "reviewed_by": review["actor"] if review else None,
            "reviewed_at": review["created_at"] if review else None}


def _latest_review(conn, tip_id: str):
    return conn.execute(
        "SELECT * FROM tip_version WHERE tip_id = ? AND status = 'confirmed' ORDER BY created_at DESC, id LIMIT 1",
        (tip_id,)).fetchone()


def _person_exists(conn, person_id: str) -> None:
    if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
        raise ValueError("请选择有效的老人档案")


@router.get("/persons/{person_id}/tips")
def list_tips(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        _person_exists(conn, person_id)
        rows = conn.execute("SELECT * FROM tip WHERE person_id = ? ORDER BY updated_at DESC, id",
                            (person_id,)).fetchall()
        items = [_public(r, _latest_review(conn, r["id"]) if r["status"] == "confirmed" else None)
                 for r in rows]
        confirmed = sum(1 for i in items if i["status"] == "confirmed")
        return {"person_id": person_id, "items": items,
                "note": "已有提示需结合当前情况核对，不代表永远有效。" if confirmed
                        else "暂无已核实提示；待核实条目不能当作依据。"}
    finally:
        conn.close()


@router.get("/admin/tips-pending")
def tips_pending(admin: dict = Depends(require_admin)) -> dict:
    """全局待复核队列（跨老人）：管理员不必先选老人即可看到积压与直达复核。"""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT t.*, p.name AS person_name, p.preferred_name AS person_preferred "
            "FROM tip t JOIN person p ON p.id = t.person_id "
            "WHERE t.status = 'pending' ORDER BY t.created_at DESC, t.id").fetchall()
        items = [{**_public(r), "person_name": r["person_preferred"] or r["person_name"]} for r in rows]
        return {"items": items, "count": len(items)}
    finally:
        conn.close()


@router.post("/tips")
def create_tip(body: TipCreateReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        _person_exists(conn, body.person_id)
        if body.source_feedback_id:
            fb = conn.execute("SELECT person_id FROM feedback WHERE id = ?",
                              (body.source_feedback_id,)).fetchone()
            if fb is None or fb["person_id"] != body.person_id:
                raise ValueError("来源反馈不存在或不属于该老人")
        tid = new_id("t")
        conn.execute(
            "INSERT INTO tip (id, person_id, content, source, source_feedback_id, conditions, exclusions, "
            "status, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (tid, body.person_id, body.content, body.source, body.source_feedback_id,
             body.conditions, body.exclusions, "pending", account["username"], now(), now()))
        audit(conn, account["username"], account["role"], "tip_create", f"tip/{tid}", None, body.content[:80])
        conn.commit()
        row = conn.execute("SELECT * FROM tip WHERE id = ?", (tid,)).fetchone()
        return {"tip": _public(row)}
    finally:
        conn.close()


@router.post("/tips/{tip_id}/review")
def review_tip(tip_id: str, body: ReviewReq, admin: dict = Depends(require_admin)) -> dict:
    if not body.reviewed:
        raise ValueError("请由人核对并明确选择确认或暂停")
    if body.status == "confirmed" and (not body.conditions.strip() or not body.exclusions.strip()):
        raise ValueError("确认必须填写适用条件与排除条件（没有已知排除项也应明确写明）")
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM tip WHERE id = ?", (tip_id,)).fetchone()
        if row is None:
            raise LookupError("提示不存在")
        if body.source_updated_at != row["updated_at"]:
            raise ValueError("提示已变化，请刷新后重新核实")
        if body.status == "confirmed" and row["status"] in ("paused", "retired") and not body.restore:
            raise ValueError("已暂停/废弃的提示要再次使用，必须由人明确选择恢复")
        conn.execute("UPDATE tip SET status = ?, conditions = ?, exclusions = ?, updated_at = ? WHERE id = ?",
                     (body.status, body.conditions, body.exclusions, now(), tip_id))
        vid = new_id("tv")
        note = body.note or ("人明确恢复后再次使用" if body.restore else
                             ("暂停" if body.status == "paused" else "人工复核"))
        conn.execute(
            "INSERT INTO tip_version (id, tip_id, status, conditions, exclusions, note, actor, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (vid, tip_id, body.status, body.conditions, body.exclusions, note, admin["username"], now()))
        audit(conn, admin["username"], "admin", "tip_review", f"tip/{tip_id}", row["status"], body.status)
        conn.commit()
        return {"tip_id": tip_id, "status": body.status, "version_id": vid}
    finally:
        conn.close()


@router.get("/tips/{tip_id}/versions")
def tip_versions(tip_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM tip WHERE id = ?", (tip_id,)).fetchone() is None:
            raise LookupError("提示不存在")
        rows = conn.execute("SELECT * FROM tip_version WHERE tip_id = ? ORDER BY created_at DESC, id",
                            (tip_id,)).fetchall()
        return {"tip_id": tip_id, "versions": [dict(r) for r in rows]}
    finally:
        conn.close()