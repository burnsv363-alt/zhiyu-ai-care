"""S1 账号管理红线：越权 403、建号留痕、停用踢会话、最后管理员保护。"""
from conftest import PASSWORD


def _login_admin(client, login):
    assert login(client, "admin").status_code == 200


def test_caregiver_cannot_manage_accounts(seeded, login):
    login(seeded, "huli")
    assert seeded.get("/api/admin/accounts").status_code == 403
    assert seeded.post("/api/admin/accounts", json={"username": "x1", "display_name": "x", "role": "caregiver", "password": "pass-12345"}).status_code == 403
    assert seeded.get("/api/admin/audit").status_code == 403


def test_create_account_and_audit(seeded, login):
    _login_admin(seeded, login)
    r = seeded.post("/api/admin/accounts", json={"username": "huli2", "display_name": "王护理", "role": "caregiver", "password": "pass-12345"})
    assert r.status_code == 200
    assert "password" not in r.json()["account"]
    listing = seeded.get("/api/admin/accounts").json()["accounts"]
    assert any(a["username"] == "huli2" for a in listing)
    audit = seeded.get("/api/admin/audit").json()["audit"]
    assert any(a["action"] == "account_create" and a["actor"] == "admin" for a in audit)


def test_duplicate_username_rejected(seeded, login):
    _login_admin(seeded, login)
    r = seeded.post("/api/admin/accounts", json={"username": "huli", "display_name": "重复", "role": "caregiver", "password": "pass-12345"})
    assert r.status_code == 400


def test_new_account_can_login(seeded, login):
    _login_admin(seeded, login)
    seeded.post("/api/admin/accounts", json={"username": "huli2", "display_name": "王护理", "role": "caregiver", "password": "pass-12345"})
    seeded.post("/api/auth/logout")
    assert login(seeded, "huli2", "pass-12345").status_code == 200


def test_disable_revokes_sessions(seeded, login):
    _login_admin(seeded, login)
    hid = seeded.get("/api/admin/accounts").json()["accounts"]
    hid = next(a["id"] for a in hid if a["username"] == "huli")
    seeded.post("/api/auth/logout")
    login(seeded, "huli")
    seeded.post("/api/auth/logout")
    login(seeded, "admin")
    assert seeded.post(f"/api/admin/accounts/{hid}/disable").status_code == 200
    assert login(seeded, "huli").status_code == 401


def test_cannot_disable_self(seeded, login):
    _login_admin(seeded, login)
    me = seeded.get("/api/auth/me").json()["account"]
    r = seeded.post(f"/api/admin/accounts/{me['id']}/disable")
    assert r.status_code == 400


def test_cannot_disable_last_admin(seeded, login):
    _login_admin(seeded, login)
    r = seeded.post("/api/admin/accounts", json={"username": "admin2", "display_name": "二号", "role": "admin", "password": "pass-12345"})
    aid2 = r.json()["account"]["id"]
    me = seeded.get("/api/auth/me").json()["account"]
    seeded.post(f"/api/admin/accounts/{aid2}/disable")
    r = seeded.post(f"/api/admin/accounts/{me['id']}/disable")
    assert r.status_code == 400


def test_reset_password(seeded, login):
    _login_admin(seeded, login)
    hid = next(a["id"] for a in seeded.get("/api/admin/accounts").json()["accounts"] if a["username"] == "huli")
    assert seeded.post(f"/api/admin/accounts/{hid}/reset-password", json={"new_password": "reset-pass-789"}).status_code == 200
    assert login(seeded, "huli", PASSWORD).status_code == 401
    assert login(seeded, "huli", "reset-pass-789").status_code == 200
    seeded.post("/api/auth/logout")
    _login_admin(seeded, login)
    audit = seeded.get("/api/admin/audit").json()["audit"]
    assert any(a["action"] == "password_reset" for a in audit)


def test_enable_restores_login(seeded, login):
    _login_admin(seeded, login)
    hid = next(a["id"] for a in seeded.get("/api/admin/accounts").json()["accounts"] if a["username"] == "huli")
    seeded.post(f"/api/admin/accounts/{hid}/disable")
    seeded.post(f"/api/admin/accounts/{hid}/enable")
    assert login(seeded, "huli").status_code == 200


def test_unknown_account_404(seeded, login):
    _login_admin(seeded, login)
    assert seeded.post("/api/admin/accounts/a-nope/disable").status_code == 404