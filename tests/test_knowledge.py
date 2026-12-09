"""S2 经验治理红线：人审才升格、条件必填、乐观并发、恢复须显式、版本留痕。"""
from conftest import make_tip


def test_caregiver_can_propose_but_not_review(seeded, login, person_id):
    login(seeded, "huli")
    r = seeded.post("/api/tips", json={"person_id": person_id, "content": "先询问本人希望怎样被称呼",
                                       "source": "护理员观察"})
    assert r.status_code == 200
    tip = r.json()["tip"]
    assert tip["status"] == "pending"
    r = seeded.post(f"/api/tips/{tip['tip_id']}/review",
                    json={"status": "confirmed", "reviewed": True,
                          "source_updated_at": tip["updated_at"],
                          "conditions": "清醒时", "exclusions": "拒绝时停止"})
    assert r.status_code == 403


def test_review_requires_human_check(seeded, login, person_id):
    tip = make_tip(seeded, login, person_id, "开始活动前先简短说明下一步", status="pending")
    login(seeded, "admin")
    r = seeded.post(f"/api/tips/{tip['tip_id']}/review",
                    json={"status": "confirmed", "reviewed": False,
                          "source_updated_at": tip["updated_at"],
                          "conditions": "清醒时", "exclusions": "拒绝时停止"})
    assert r.status_code == 400


def test_confirm_requires_conditions_and_exclusions(seeded, login, person_id):
    tip = make_tip(seeded, login, person_id, "把杯子放在看得见的地方", status="pending")
    login(seeded, "admin")
    r = seeded.post(f"/api/tips/{tip['tip_id']}/review",
                    json={"status": "confirmed", "reviewed": True,
                          "source_updated_at": tip["updated_at"], "conditions": "", "exclusions": ""})
    assert r.status_code == 400


def test_stale_review_rejected(seeded, login, person_id):
    tip = make_tip(seeded, login, person_id, "饭前说一声今天吃什么")
    login(seeded, "admin")
    r = seeded.post(f"/api/tips/{tip['tip_id']}/review",
                    json={"status": "paused", "reviewed": True,
                          "source_updated_at": "1999-01-01T00:00:00+08:00",
                          "conditions": "", "exclusions": ""})
    assert r.status_code == 400
    assert "刷新" in r.json()["error"]


def test_pause_and_explicit_restore(seeded, login, person_id):
    tip = make_tip(seeded, login, person_id, "午后愿意听收音机")
    login(seeded, "admin")
    r = seeded.post(f"/api/tips/{tip['tip_id']}/review",
                    json={"status": "paused", "reviewed": True,
                          "source_updated_at": tip["updated_at"], "conditions": "", "exclusions": ""})
    assert r.status_code == 200
    listing = seeded.get(f"/api/persons/{person_id}/tips").json()["items"]
    paused = next(t for t in listing if t["tip_id"] == tip["tip_id"])
    assert paused["status"] == "paused"
    r = seeded.post(f"/api/tips/{tip['tip_id']}/review",
                    json={"status": "confirmed", "reviewed": True,
                          "source_updated_at": paused["updated_at"],
                          "conditions": "本人愿意时", "exclusions": "拒绝时停止"})
    assert r.status_code == 400
    r = seeded.post(f"/api/tips/{tip['tip_id']}/review",
                    json={"status": "confirmed", "reviewed": True, "restore": True,
                          "source_updated_at": paused["updated_at"],
                          "conditions": "本人愿意时", "exclusions": "拒绝时停止"})
    assert r.status_code == 200


def test_versions_append_only(seeded, login, person_id):
    tip = make_tip(seeded, login, person_id, "用蓝毛巾擦脸")
    login(seeded, "admin")
    seeded.post(f"/api/tips/{tip['tip_id']}/review",
                json={"status": "paused", "reviewed": True,
                      "source_updated_at": tip["updated_at"], "conditions": "", "exclusions": ""})
    versions = seeded.get(f"/api/tips/{tip['tip_id']}/versions").json()["versions"]
    assert len(versions) == 2
    assert {v["status"] for v in versions} == {"confirmed", "paused"}
    assert all(v["actor"] == "admin" for v in versions)


def test_review_audited(seeded, login, person_id):
    make_tip(seeded, login, person_id, "先说一声再开始")
    login(seeded, "admin")
    audit = seeded.get("/api/admin/audit").json()["audit"]
    actions = {a["action"] for a in audit}
    assert "tip_create" in actions and "tip_review" in actions


def test_cross_person_feedback_source_rejected(seeded, login, person_id):
    login(seeded, "admin")
    r = seeded.post("/api/tips", json={"person_id": person_id, "content": "x", "source": "s",
                                       "source_feedback_id": "fb-nope"})
    assert r.status_code == 400


def test_unknown_tip_404(seeded, login):
    login(seeded, "huli")
    assert seeded.get("/api/tips/t-nope/versions").status_code == 404


def test_pending_tip_listed_as_not_usable(seeded, login, person_id):
    make_tip(seeded, login, person_id, "旧记录里写过的一条", status="pending")
    login(seeded, "huli")
    body = seeded.get(f"/api/persons/{person_id}/tips").json()
    assert body["items"][0]["status"] == "pending"
    assert "暂无已核实提示" in body["note"]