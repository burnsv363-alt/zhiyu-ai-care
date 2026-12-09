"""认证：登录 / 登出 / 当前用户 / 改密 / 自助注册。
登录成功同时下发两枚 Cookie：JWT（RS256，无状态）与数据库会话（可撤销）。
失败 5 次锁 15 分钟；锁定期接口回剩余秒数，前端据此倒计时，不让用户干猜。"""
import json
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from core import db, jwt_rsa
from core.audit import audit, new_id, now
from core.auth import COOKIE, COOKIE_JWT, create_session, get_account, session_ttl
from core.errors import AuthError, ForbiddenError
from core.security import USERNAME_RE, check_password_policy, hash_password, token_id, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

MAX_FAILURES = 5
LOCK_MINUTES = 15


class LoginReq(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class PasswordReq(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class RegisterReq(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    display_name: str = Field(default="", max_length=64)
    password: str = Field(min_length=1, max_length=128)


def _public(row) -> dict:
    return {"id": row["id"], "username": row["username"], "role": row["role"],
            "display_name": row["display_name"],
            "must_change_password": row["must_change_password"]}


def _lock_left(row) -> int:
    """锁定还剩多少秒；没锁返回 0。"""
    if not row["locked_until"]:
        return 0
    left = (datetime.fromisoformat(row["locked_until"]) - datetime.now().astimezone()).total_seconds()
    return max(0, int(left))


def _set_auth_cookies(response: Response, row, conn) -> dict:
    ttl = int(session_ttl().total_seconds())
    token, expires = create_session(conn, row["id"])
    jwt_token = jwt_rsa.issue({"id": row["id"], "username": row["username"], "role": row["role"],
                               "display_name": row["display_name"], "sid": token_id(token)}, ttl_seconds=ttl)
    response.set_cookie(COOKIE, token, max_age=ttl, httponly=True, samesite="strict", path="/")
    response.set_cookie(COOKIE_JWT, jwt_token, max_age=ttl, httponly=True, samesite="strict", path="/")
    return {"expires_at": expires, "jwt_alg": jwt_rsa.ALG, "jwt_ttl_sec": ttl}


@router.post("/login")
def login(body: LoginReq, response: Response) -> dict:
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM account WHERE username = ?", (body.username.strip(),)).fetchone()
        if row is None:
            # 不区分「用户名不存在」与「密码错」，避免枚举账号；只记内部留痕。
            audit(conn, body.username, "system", "login_failed", "auth", None, "用户名不存在")
            conn.commit()
            raise AuthError("用户名或密码不正确")
        if row["status"] != "active":
            raise AuthError("账号已停用，请联系机构管理员")
        left = _lock_left(row)
        if left > 0:
            raise ForbiddenError(f"密码连错 {MAX_FAILURES} 次，账号锁定中：还剩 {left // 60} 分 {left % 60} 秒")
        if not verify_password(row["password_hash"], body.password):
            failures = row["failed_attempts"] + 1
            locked = None
            if failures >= MAX_FAILURES:
                locked = (datetime.now().astimezone() + timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="seconds")
            conn.execute("UPDATE account SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                         (failures, locked, row["id"]))
            audit(conn, body.username, "system", "login_failed", f"account/{row['id']}", None,
                  json.dumps({"failures": failures, "locked": bool(locked)}, ensure_ascii=False))
            conn.commit()
            # 文案与「用户名不存在」保持一字不差：多说一个字就能被拿去枚举账号。
            # 还能错几次由 /api/auth/lock-status 单独查，不塞进错误正文。
            raise AuthError("用户名或密码不正确")
        conn.execute("UPDATE account SET failed_attempts = 0, locked_until = NULL, updated_at = ? WHERE id = ?",
                     (now(), row["id"]))
        extra = _set_auth_cookies(response, row, conn)
        audit(conn, row["username"], row["role"], "login", f"account/{row['id']}")
        conn.commit()
        return {"account": _public(row), **extra}
    finally:
        conn.close()


@router.get("/lock-status")
def lock_status(username: str) -> dict:
    """登录页轮询用：还剩多少秒能再试、还能错几次。查不到账号也按「未锁定」返回，不泄漏账号是否存在。"""
    conn = db.connect()
    try:
        row = conn.execute("SELECT failed_attempts, locked_until FROM account WHERE username = ?",
                           (username.strip(),)).fetchone()
    finally:
        conn.close()
    if row is None:
        return {"locked": False, "retry_after_sec": 0, "failures_left": MAX_FAILURES, "max_failures": MAX_FAILURES}
    left = _lock_left(row)
    return {"locked": left > 0, "retry_after_sec": left,
            "failures_left": max(0, MAX_FAILURES - row["failed_attempts"]),
            "max_failures": MAX_FAILURES}


@router.post("/register")
def register(body: RegisterReq) -> dict:
    """自助注册：只建护理员账号，建完回登录页登录（不自动登入，避免绕过密码修改流程）。"""
    username = body.username.strip()
    if not USERNAME_RE.match(username):
        raise ValueError("用户名只能是 2–64 位字母、数字、下划线或连字符（中文名请填「显示名」）")
    check_password_policy(body.password, username)
    display_name = body.display_name.strip() or username
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM account WHERE username = ?", (username,)).fetchone():
            raise ValueError("用户名已存在，换一个，或直接登录")
        aid = new_id("a")
        conn.execute(
            "INSERT INTO account (id, username, password_hash, role, display_name, must_change_password, "
            "created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (aid, username, hash_password(body.password), "caregiver", display_name, 0,
             "self", now(), now()))
        audit(conn, username, "caregiver", "register", f"account/{aid}", None, "自助注册（护理员）")
        conn.commit()
        return {"ok": True, "account": {"username": username, "display_name": display_name, "role": "caregiver"},
                "next": "现在用这个用户名和密码登录"}
    finally:
        conn.close()


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    account = get_account(request)
    if account.get("session_id"):
        conn = db.connect()
        try:
            conn.execute("UPDATE session SET revoked_at = ? WHERE id = ?", (now(), account["session_id"]))
            audit(conn, account["username"], account["role"], "logout", f"account/{account['id']}")
            conn.commit()
        finally:
            conn.close()
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(COOKIE_JWT, path="/")
    return {"ok": True}


@router.get("/me")
def me(account: dict = Depends(get_account)) -> dict:
    return {"account": account}


@router.get("/jwks")
def jwks() -> dict:
    """公钥 JWK：只含模数 n 与指数 e，用来验签，不含任何私钥材料。"""
    return {"keys": [jwt_rsa.public_jwk()]}


@router.post("/password")
def change_password(body: PasswordReq, request: Request, response: Response) -> dict:
    account = get_account(request)
    check_password_policy(body.new_password, account["username"])
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM account WHERE id = ?", (account["id"],)).fetchone()
        if not verify_password(row["password_hash"], body.current_password):
            raise AuthError("当前密码不正确")
        conn.execute("UPDATE account SET password_hash = ?, must_change_password = 0, updated_at = ? WHERE id = ?",
                     (hash_password(body.new_password), now(), account["id"]))
        conn.execute("UPDATE session SET revoked_at = ? WHERE account_id = ? AND id <> ? AND revoked_at IS NULL",
                     (now(), account["id"], account.get("session_id") or ""))
        audit(conn, account["username"], account["role"], "password_change", f"account/{account['id']}")
        conn.commit()
        # 改密后给当前这台设备重签一枚新 JWT，其它会话已被 revoke。
        extra = _set_auth_cookies(response, row, conn)
        conn.commit()
        return {"ok": True, **extra}
    finally:
        conn.close()
