"""会话认证：两条腿——JWT（RS256，无状态）与数据库会话（可撤销）。
优先认 JWT；JWT 缺失或失效时回落 session 表。两者都失效才判未登录。
依赖注入：get_account（任何登录角色）、require_admin（管理员）。"""
import os
import sqlite3
from datetime import datetime, timedelta

from fastapi import Request

from core import db, jwt_rsa
from core.audit import now
from core.errors import AuthError, ForbiddenError
from core.security import token_id

COOKIE = "zhiyu_session"
COOKIE_JWT = "zhiyu_jwt"


def session_ttl() -> timedelta:
    return timedelta(hours=float(os.environ.get("SESSION_TTL_HOURS", "12")))


def create_session(conn: sqlite3.Connection, account_id: str) -> tuple[str, str]:
    from core.security import new_token
    token = new_token()
    expires = (datetime.now().astimezone() + session_ttl()).isoformat(timespec="seconds")
    conn.execute("INSERT INTO session (id, account_id, created_at, expires_at) VALUES (?,?,?,?)",
                 (token_id(token), account_id, now(), expires))
    return token, expires


def _load_account(conn: sqlite3.Connection, token: str) -> sqlite3.Row:
    return conn.execute(
        "SELECT a.id, a.username, a.role, a.display_name, a.status, a.must_change_password, "
        "s.expires_at, s.revoked_at, s.id AS session_id "
        "FROM session s JOIN account a ON a.id = s.account_id WHERE s.id = ?",
        (token_id(token),)).fetchone()


def _account_from_claims(claims: dict) -> dict:
    """JWT 必须绑定有效 session id，停用/登出/过期/改密后均立刻失效。"""
    sid = claims.get("sid")
    if not sid:
        raise AuthError("会话已失效，请重新登录")
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT a.id, a.username, a.role, a.display_name, a.status, a.must_change_password, "
            "s.expires_at, s.revoked_at, s.id AS session_id "
            "FROM session s JOIN account a ON a.id = s.account_id "
            "WHERE s.id = ? AND a.id = ?",
            (sid, claims.get("sub"))).fetchone()
        if row is None or row["revoked_at"] is not None:
            raise AuthError("会话已失效，请重新登录")
        if datetime.fromisoformat(row["expires_at"]) <= datetime.now().astimezone():
            raise AuthError("会话已过期，请重新登录")
        if row["status"] != "active":
            raise AuthError("账号已停用")
        return {"id": row["id"], "username": row["username"], "role": row["role"],
                "display_name": row["display_name"], "session_id": row["session_id"],
                "must_change_password": row["must_change_password"], "via": "jwt"}
    finally:
        conn.close()


def get_account(request: Request) -> dict:
    jwt_token = request.cookies.get(COOKIE_JWT)
    if jwt_token:
        try:
            return _account_from_claims(jwt_rsa.verify(jwt_token))
        except jwt_rsa.TokenError:
            pass  # JWT 坏了不算登录失败，继续看会话 Cookie
    token = request.cookies.get(COOKIE)
    if not token:
        raise AuthError("未登录")
    conn = db.connect()
    try:
        row = _load_account(conn, token)
        if row is None or row["revoked_at"] is not None:
            raise AuthError("会话已失效，请重新登录")
        if datetime.fromisoformat(row["expires_at"]) <= datetime.now().astimezone():
            raise AuthError("会话已过期，请重新登录")
        if row["status"] != "active":
            raise AuthError("账号已停用")
        return {"id": row["id"], "username": row["username"], "role": row["role"],
                "display_name": row["display_name"], "session_id": row["session_id"],
                "must_change_password": row["must_change_password"]}
    finally:
        conn.close()


def require_password_changed(request: Request) -> dict:
    """首登强制改密闸：未改初始密码者只放行改密/登出/查看自己，其余一律 403。"""
    account = get_account(request)
    if account["must_change_password"]:
        raise ForbiddenError("初始密码尚未修改：请先修改密码后再使用其他功能")
    return account


def require_admin(request: Request) -> dict:
    account = require_password_changed(request)
    if account["role"] != "admin":
        raise ForbiddenError("需要管理员权限")
    return account