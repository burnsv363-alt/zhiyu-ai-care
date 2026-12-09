"""S3 事件与交接红线（移植旧确认链）：草稿不落库、回读409、幂等、纠错留痕、办结不改原记录。"""
from conftest import PASSWORD


def _draft(client, person_id, action, **kw):
    return client.post("/api/events/draft", json={"person_id": person_id, "action": action, **kw})


def _db():
    from core import db
    return db.connect()


def test_requires_login(seeded, person_id):
    assert _draft(seeded, person_id, "午饭吃了半碗").status_code == 401


def test_draft_not_persisted(seeded, login, person_id):
    login(seeded, "huli")
    r = _draft(seeded, person_id, "午饭吃了半碗面")
    assert r.status_code == 200
    conn = _db()
    n = conn.execute("SELECT count(*) c FROM event").fetchone()["c"]
    conn.close()
    assert n == 0
    listing = seeded.get(f"/api/persons/{person_id}/events").json()
    assert len(listing["drafts"]) == 1 and listing["events"] == []
    ho = seeded.get(f"/api/persons/{person_id}/handover").json()
    assert ho["events"] == []


def test_key_verb_readback_gate(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "拒服晚间降压药").json()
    assert d["card"]["readback"]["needed"] is True and "药" in d["card"]["readback"]["verbs"]
    r = seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"]})
    assert r.status_code == 409
    r = seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"], "readback_ok": True})
    assert r.status_code == 200
    assert r.json()["confirmed_by"] == "huli"


def test_no_readback_for_plain_text(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "在阳台晒太阳，情绪平稳").json()
    assert d["card"]["readback"]["needed"] is False
    r = seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"]})
    assert r.status_code == 200


def test_confirm_idempotent(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "晚上喝了水").json()
    body = {"draft_id": d["draft_id"], "readback_ok": True}
    r1 = seeded.post("/api/events/confirm", json=body)
    r2 = seeded.post("/api/events/confirm", json=body)
    assert r1.json()["event_id"] == r2.json()["event_id"]
    conn = _db()
    n = conn.execute("SELECT count(*) c FROM event").fetchone()["c"]
    conn.close()
    assert n == 1


def test_draft_ttl_expiry(seeded, login, person_id, monkeypatch):
    login(seeded, "huli")
    monkeypatch.setenv("DRAFT_TTL_SEC", "0")
    d = _draft(seeded, person_id, "过一会儿就该没了").json()
    r = seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"], "readback_ok": True})
    assert r.status_code == 404


def test_risk_flagged(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "她说胸口压得慌").json()
    assert any("胸口" in x or "压得慌" in x for x in d["card"]["risk"])


def test_handover_only_confirmed(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "午饭吃了半碗面", followup=None).json()
    seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"], "readback_ok": True, "followup": "确认探视时间"})
    ho = seeded.get(f"/api/persons/{person_id}/handover").json()
    assert len(ho["events"]) == 1
    assert len(ho["open_followups"]) == 1
    assert ho["open_followups"][0]["followup"] == "确认探视时间"


def test_revise_keeps_history(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "5 床中午没吃饭").json()
    eid = seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"], "readback_ok": True}).json()["event_id"]
    r = seeded.post(f"/api/events/{eid}/revise", json={"action": "是 6 床，不是 5 床"})
    assert r.status_code == 200
    new_eid = r.json()["event_id"]
    conn = _db()
    old = conn.execute("SELECT status FROM event WHERE id = ?", (eid,)).fetchone()
    new = conn.execute("SELECT status, corrects_id, confirmed_by FROM event WHERE id = ?", (new_eid,)).fetchone()
    conn.close()
    assert old["status"] == "void"
    assert new["status"] == "confirmed" and new["corrects_id"] == eid and new["confirmed_by"] == "huli"
    ho = seeded.get(f"/api/persons/{person_id}/handover").json()
    ids = [e["id"] for e in ho["events"]]
    assert eid not in ids and new_eid in ids


def test_revise_draft_rejected(seeded, login, person_id):
    login(seeded, "huli")
    assert seeded.post("/api/events/e-nope/revise", json={"action": "x"}).status_code == 404


def test_close_followup(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "拒服晚间降压药").json()
    eid = seeded.post("/api/events/confirm",
                      json={"draft_id": d["draft_id"], "readback_ok": True, "followup": "向医生报告"}).json()["event_id"]
    r = seeded.post(f"/api/followups/{eid}/close", json={"note": "已告知医生"})
    assert r.status_code == 200
    ho = seeded.get(f"/api/persons/{person_id}/handover").json()
    assert ho["open_followups"] == [] and len(ho["closed_followups"]) == 1
    assert ho["closed_followups"][0]["closed_by"] == "huli"
    conn = _db()
    row = conn.execute("SELECT action, followup, status FROM event WHERE id = ?", (eid,)).fetchone()
    conn.close()
    assert row["followup"] == "向医生报告" and row["status"] == "confirmed"
    r = seeded.post(f"/api/followups/{eid}/close", json={})
    assert r.status_code == 400


def test_close_without_followup_rejected(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "在阳台晒太阳").json()
    eid = seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"]}).json()["event_id"]
    assert seeded.post(f"/api/followups/{eid}/close", json={}).status_code == 400
    assert seeded.post("/api/followups/e-nope/close", json={}).status_code == 404


def test_claim(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "夜里起夜 2 次").json()
    eid = seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"], "readback_ok": True}).json()["event_id"]
    r = seeded.post("/api/handover/claim", json={"event_id": eid})
    assert r.status_code == 200 and r.json()["claimed_by"] == "huli"
    r = seeded.post("/api/handover/claim", json={"event_id": eid})
    assert r.status_code == 400
    ho = seeded.get(f"/api/persons/{person_id}/handover").json()
    assert ho["events"][0]["id"] == eid


def test_claim_unknown_404(seeded, login):
    login(seeded, "huli")
    assert seeded.post("/api/handover/claim", json={"event_id": "e-nope"}).status_code == 404


def test_event_audited(seeded, login, person_id):
    login(seeded, "huli")
    d = _draft(seeded, person_id, "午饭吃了半碗面").json()
    seeded.post("/api/events/confirm", json={"draft_id": d["draft_id"], "readback_ok": True})
    login(seeded, "admin")
    audit = seeded.get("/api/admin/audit").json()["audit"]
    assert any(a["action"] == "event_confirm" and a["actor"] == "huli" for a in audit)