"""账号管理（仅管理员）：建号 / 停用 / 启用 / 重置密码。全部留痕；密码永不回传。"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from core import db
from core.audit import audit, new_id, now
from core.auth import require_admin
from core.security import USERNAME_RE, check_password_policy, hash_password

router = APIRouter(prefix="/api/admin/accounts", tags=["admin"])





class CreateReq(BaseModel):
    # 校验放在函数里做：pydantic 的 422 报错是英文正则串，管理员看不懂。
    username: str = Field(min_length=1, max_length=64)
    display_name: str = Field(default="", max_length=64)
    role: str = Field(default="caregiver", max_length=16)
    password: str = Field(min_length=1, max_length=128)


class ResetReq(BaseModel):
    new_password: str = Field(min_length=1, max_length=128)


def _public(row) -> dict:
    return {"id": row["id"], "username": row["username"], "role": row["role"],
            "display_name": row["display_name"], "status": row["status"],
            "must_change_password": row["must_change_password"],
            "created_at": row["created_at"]}


@router.get("")
def list_accounts(admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM account ORDER BY created_at").fetchall()
        return {"accounts": [_public(r) for r in rows]}
    finally:
        conn.close()


@router.post("")
def create_account(body: CreateReq, admin: dict = Depends(require_admin)) -> dict:
    username = body.username.strip()
    if not USERNAME_RE.match(username):
        raise ValueError("用户名只能是 2–64 位字母、数字、下划线或连字符（中文名请填「显示名」）")
    display_name = body.display_name.strip() or username
    if body.role not in ("caregiver", "admin"):
        raise ValueError("角色只能选护理员或管理员")
    check_password_policy(body.password, username)
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM account WHERE username = ?", (username,)).fetchone():
            raise ValueError("用户名已存在，换一个")
        aid = new_id("a")
        conn.execute(
            "INSERT INTO account (id, username, password_hash, role, display_name, must_change_password, "
            "created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (aid, username, hash_password(body.password), body.role, display_name, 1,
             admin["username"], now(), now()))
        audit(conn, admin["username"], "admin", "account_create", f"account/{aid}", None,
              f"{username} / {body.role}")
        conn.commit()
        row = conn.execute("SELECT * FROM account WHERE id = ?", (aid,)).fetchone()
        return {"account": _public(row)}
    finally:
        conn.close()


def _target(conn, account_id: str):
    row = conn.execute("SELECT * FROM account WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise LookupError("账号不存在")
    return row


def _revoke_sessions(conn, account_id: str) -> None:
    conn.execute("UPDATE session SET revoked_at = ? WHERE account_id = ? AND revoked_at IS NULL",
                 (now(), account_id))


@router.post("/{account_id}/disable")
def disable(account_id: str, admin: dict = Depends(require_admin)) -> dict:
    if account_id == admin["id"]:
        raise ValueError("不能停用当前登录的账号")
    conn = db.connect()
    try:
        row = _target(conn, account_id)
        if row["role"] == "admin":
            others = conn.execute(
                "SELECT count(*) c FROM account WHERE role = 'admin' AND status = 'active' AND id <> ?",
                (account_id,)).fetchone()["c"]
            if others == 0:
                raise ValueError("不能停用最后一位活跃管理员")
        conn.execute("UPDATE account SET status = 'disabled', updated_at = ? WHERE id = ?", (now(), account_id))
        _revoke_sessions(conn, account_id)
        audit(conn, admin["username"], "admin", "account_disable", f"account/{account_id}",
              row["status"], "disabled")
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.post("/{account_id}/enable")
def enable(account_id: str, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        row = _target(conn, account_id)
        conn.execute("UPDATE account SET status = 'active', failed_attempts = 0, locked_until = NULL, updated_at = ? WHERE id = ?",
                     (now(), account_id))
        audit(conn, admin["username"], "admin", "account_enable", f"account/{account_id}",
              row["status"], "active")
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.post("/{account_id}/reset-password")
def reset_password(account_id: str, body: ResetReq, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        row = _target(conn, account_id)
        check_password_policy(body.new_password, row["username"])
        conn.execute("UPDATE account SET password_hash = ?, must_change_password = 1, failed_attempts = 0, "
                     "locked_until = NULL, updated_at = ? WHERE id = ?",
                     (hash_password(body.new_password), now(), account_id))
        _revoke_sessions(conn, account_id)
        audit(conn, admin["username"], "admin", "password_reset", f"account/{account_id}")
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()