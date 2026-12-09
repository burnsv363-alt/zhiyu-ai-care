"""S1 认证红线：401/403、哈希存储、会话失效、锁定、改密。"""
from datetime import datetime, timedelta

from conftest import PASSWORD


def _db():
    from core import db
    return db.connect()


def test_login_sets_secure_cookie(seeded, login):
    r = login(seeded, "admin")
    assert r.status_code == 200
    cookie = r.headers.get("set-cookie", "")
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie.lower().replace("samesite=strict", "SameSite=strict") or "samesite=strict" in cookie.lower()
    assert r.json()["account"]["role"] == "admin"
    assert "password" not in r.text.lower().replace("password_hash", "").replace("must_change_password", "")


def test_me_requires_login(seeded):
    assert seeded.get("/api/auth/me").status_code == 401


def test_wrong_password_and_unknown_user_same_error(seeded, login):
    r1 = login(seeded, "admin", "wrong-password")
    r2 = login(seeded, "nobody", "wrong-password")
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["error"] == r2.json()["error"]


def test_password_stored_as_argon2_hash(seeded):
    conn = _db()
    row = conn.execute("SELECT password_hash FROM account WHERE username = 'admin'").fetchone()
    conn.close()
    assert row["password_hash"].startswith("$argon2")
    assert PASSWORD not in row["password_hash"]


def test_expired_session_rejected(seeded, login):
    """JWT 绑定了数据库 session id（sid）：数据库会话过期即两者一起失效，防止注销/过期令牌继续访问。"""
    login(seeded, "admin")
    conn = _db()
    past = (datetime.now().astimezone() - timedelta(hours=1)).isoformat(timespec="seconds")
    conn.execute("UPDATE session SET expires_at = ?", (past,))
    conn.commit()
    conn.close()
    jwt = seeded.cookies.get("zhiyu_jwt")
    assert jwt, "登录应同时下发 JWT"
    seeded.cookies.delete("zhiyu_jwt")
    assert seeded.get("/api/auth/me").status_code == 401
    r = seeded.get("/api/auth/me", headers={"Cookie": f"zhiyu_jwt={jwt}"})
    assert r.status_code == 401


def test_logout_revokes_session(seeded, login):
    login(seeded, "admin")
    jwt = seeded.cookies.get("zhiyu_jwt")
    assert jwt
    assert seeded.post("/api/auth/logout").status_code == 200
    assert seeded.get("/api/auth/me").status_code == 401
    # 旧 JWT 重放也必须被拒绝（session 已在登出时撤销）
    assert seeded.get("/api/auth/me", headers={"Cookie": f"zhiyu_jwt={jwt}"}).status_code == 401


def test_disabled_account_session_invalid(seeded, login):
    login(seeded, "huli")
    conn = _db()
    conn.execute("UPDATE account SET status = 'disabled' WHERE username = 'huli'")
    conn.commit()
    conn.close()
    assert seeded.get("/api/auth/me").status_code == 401


def test_lockout_after_five_failures(seeded, login):
    for _ in range(5):
        assert login(seeded, "admin", "wrong-password").status_code == 401
    r = login(seeded, "admin", PASSWORD)
    assert r.status_code == 403
    assert "锁定" in r.json()["error"]
    conn = _db()
    past = (datetime.now().astimezone() - timedelta(minutes=1)).isoformat(timespec="seconds")
    conn.execute("UPDATE account SET locked_until = ? WHERE username = 'admin'", (past,))
    conn.commit()
    conn.close()
    assert login(seeded, "admin", PASSWORD).status_code == 200


def test_change_password_requires_current(seeded, login):
    login(seeded, "huli")
    r = seeded.post("/api/auth/password", json={"current_password": "wrong", "new_password": "new-pass-456"})
    assert r.status_code == 401
    r = seeded.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "new-pass-456"})
    assert r.status_code == 200
    assert login(seeded, "huli", PASSWORD).status_code == 401
    assert login(seeded, "huli", "new-pass-456").status_code == 200


def test_change_password_revokes_other_sessions(seeded, login):
    login(seeded, "huli")
    other = seeded  # same client keeps cookie; simulate second session via direct insert
    conn = _db()
    from core.auth import create_session
    token2, _ = create_session(conn, conn.execute("SELECT id FROM account WHERE username='huli'").fetchone()["id"])
    conn.commit()
    conn.close()
    seeded.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "new-pass-456"})
    conn = _db()
    from core.security import token_id
    row = conn.execute("SELECT revoked_at FROM session WHERE id = ?", (token_id(token2),)).fetchone()
    conn.close()
    assert row["revoked_at"] is not None


def test_short_password_rejected(seeded, login):
    login(seeded, "admin")
    r = seeded.post("/api/admin/accounts", json={"username": "new1", "display_name": "新", "role": "caregiver", "password": "short"})
    assert r.status_code == 400


def test_login_audited(seeded, login):
    login(seeded, "admin")
    login(seeded, "admin", "wrong-password")
    conn = _db()
    actions = [r["action"] for r in conn.execute("SELECT action FROM audit")]
    conn.close()
    assert "login" in actions
    assert "login_failed" in actions