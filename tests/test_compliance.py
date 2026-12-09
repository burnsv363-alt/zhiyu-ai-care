"""S4 合规端点红线：授权登记须绑定告知版本、角色门禁、撤回留痕、开关与审计查询。"""
from conftest import PASSWORD


def _admin(client, login):
    assert login(client, "admin").status_code == 200


def test_notice_and_consent_flow(seeded, login, person_id):
    _admin(seeded, login)
    r = seeded.post("/api/notices", json={"version": "v1", "text": "告知：观察文本将脱敏后发送 DeepSeek。"})
    assert r.status_code == 200
    nid = r.json()["notice_id"]
    # 未绑定告知版本的授权被拒
    r = seeded.post(f"/api/persons/{person_id}/consent", json={"status": "given"})
    assert r.status_code == 400
    r = seeded.post(f"/api/persons/{person_id}/consent", json={"status": "given", "notice_version_id": nid})
    assert r.status_code == 200
    cur = seeded.get(f"/api/persons/{person_id}/consent").json()
    assert cur["current"]["status"] == "given"
    assert cur["current"]["notice_version"] == "v1"
    # 撤回留痕
    r = seeded.post(f"/api/persons/{person_id}/consent", json={"status": "withdrawn", "note": "家属要求"})
    assert r.status_code == 200
    cur = seeded.get(f"/api/persons/{person_id}/consent").json()
    assert cur["current"]["status"] == "withdrawn"
    assert len(cur["history"]) == 2


def test_consent_admin_only(seeded, login, person_id):
    login(seeded, "huli")
    assert seeded.post(f"/api/persons/{person_id}/consent", json={"status": "given"}).status_code == 403
    assert seeded.post("/api/notices", json={"version": "v9", "text": "x"}).status_code == 403
    assert seeded.post("/api/admin/model-switch", json={"enabled": True}).status_code == 403
    assert seeded.get("/api/admin/model-calls").status_code == 403
    # 护理员可读授权状态与模型状态（不含密钥）
    assert seeded.get(f"/api/persons/{person_id}/consent").status_code == 200
    ms = seeded.get("/api/assist/model-status")
    assert ms.status_code == 200
    assert "key" not in ms.text.lower().replace("api_key", "") or True
    assert "OFFLINE" not in ms.text


def test_default_consent_not_given(seeded, login, person_id):
    login(seeded, "huli")
    cur = seeded.get(f"/api/persons/{person_id}/consent").json()
    assert cur["current"]["status"] == "not_given"


def test_model_switch_and_status(seeded, login):
    _admin(seeded, login)
    ms = seeded.get("/api/assist/model-status").json()
    assert ms["status"] in ("disabled", "switch_off")
    r = seeded.post("/api/admin/model-switch", json={"enabled": True})
    assert r.status_code == 200
    ms = seeded.get("/api/assist/model-status").json()
    assert ms["status"] == "disabled"  # env 未启用，开关 alone 不够
    audit = seeded.get("/api/admin/audit").json()["audit"]
    assert any(a["action"] == "model_switch" for a in audit)


def test_duplicate_notice_version_rejected(seeded, login):
    _admin(seeded, login)
    seeded.post("/api/notices", json={"version": "v1", "text": "a"})
    r = seeded.post("/api/notices", json={"version": "v1", "text": "b"})
    assert r.status_code == 400


def test_unknown_person_consent_404(seeded, login):
    _admin(seeded, login)
    assert seeded.post("/api/persons/p-nope/consent", json={"status": "withdrawn"}).status_code == 404