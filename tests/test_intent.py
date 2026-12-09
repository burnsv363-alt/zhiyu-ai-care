"""S8 意图闭环红线：空库不硬猜、低置信不推断、draft 不检索、负例降权、人确认才入库、
关键动词回读、幂等、归属校验、结构化记录、沙箱隔离。临时库，不碰开发库。"""
import json

import pytest

from conftest import make_tip


def _db():
    from core import db
    return db.connect()


def insert_case(pid, expression, category, action="递了外套", outcome="老人说暖和了",
                weight=1.0, status="confirmed", detail="觉得冷"):
    from core import db
    from core.audit import new_id, now
    from modules.intent import _norm
    conn = db.connect()
    cid = new_id("ec")
    conn.execute(
        "INSERT INTO elder_case (id,person_id,expression,expression_norm,intent_category,intent_detail,"
        "action,outcome,weight_real,status,confirmed_by,confirmed_at,created_by,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (cid, pid, expression, _norm(expression), category, detail, action, outcome, weight, status,
         "admin" if status == "confirmed" else None, now() if status == "confirmed" else None,
         "test", now(), now()))
    conn.commit()
    conn.close()
    return cid


def make_session(client, pid, transcript, category="need", **kw):
    body = {"person_id": pid, "transcript": transcript, "category_id": category,
            "selected_tip_ids": [], "selected_case_ids": [],
            "idempotency_key": kw.pop("key", "s-" + transcript[:8])}
    body.update(kw)
    r = client.post("/api/intent/sessions", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def fb_body(pid, sid, kind="action_eval", **kw):
    base = {"person_id": pid, "session_id": sid, "kind": kind, "action": "递了外套",
            "observed_text": "老人点头说暖和了", "confirmed": True, "idempotency_key": "f-" + sid[:8]}
    if kind == "action_eval":
        base["satisfied"] = True
    else:
        base["actual_category"] = "need"
    base.update(kw)
    return base


# ── 登录闸与目录 ─────────────────────────────
def test_requires_login(seeded, person_id):
    assert seeded.post("/api/intent/match", json={"person_id": person_id, "transcript":"凉"}).status_code == 401
    assert seeded.get("/api/intent/categories").status_code == 401
    assert seeded.get(f"/api/intent/persons/{person_id}/cases").status_code == 401


def test_categories_catalog(seeded, login):
    login(seeded, "huli")
    cats = seeded.get("/api/intent/categories").json()["categories"]
    assert [c["category_id"] for c in cats] == ["discomfort", "need", "social", "emotion", "refusal", "other"]


# ── 冷启动：空库只给类别不硬猜 ─────────────────
def test_cold_start_no_hard_guess(seeded, login, person_id):
    login(seeded, "huli")
    r = seeded.post("/api/intent/match", json={"person_id": person_id, "transcript": "那啥……那个……凉"}).json()
    assert r["state"] == "cold_start"
    assert len(r["intent_candidates"]) == 6
    assert all(c["cases"] == [] and c["score"] == 0 for c in r["intent_candidates"])
    assert "不硬猜" in r["message"]
    assert r["action_candidates"]["case_actions"] == []


def test_cold_start_correction_becomes_first_confirmed_case(seeded, login, person_id):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "那啥……那个……凉", category="discomfort", key="cold1")
    r = seeded.post("/api/intent/feedback", json=fb_body(
        person_id, s["session_id"], kind="intent_correction", actual_category="need",
        observed_text="加了外套后老人说暖和了", idempotency_key="cold-f1")).json()
    assert r["confirmed_case"]["status"] == "confirmed"
    assert r["confirmed_case"]["intent_category"] == "need"
    assert r["confirmed_case"]["weight_real"] == 1.0
    m = seeded.post("/api/intent/match", json={"person_id": person_id, "transcript": "那个……凉"}).json()
    assert m["state"] == "ranked"
    assert m["intent_candidates"][0]["category_id"] == "need"
    assert len(m["intent_candidates"][0]["cases"]) == 1


# ── 低置信闸：不推断 ─────────────────────────
def test_low_confidence_no_inference_even_with_cases(seeded, login, person_id):
    insert_case(person_id, "那个……凉", "need")
    login(seeded, "huli")
    r = seeded.post("/api/intent/match", json={
        "person_id": person_id, "transcript": "那个……凉", "low_confidence": True, "confidence": 0.2}).json()
    assert r["state"] == "low_confidence"
    assert all(c["cases"] == [] for c in r["intent_candidates"])
    assert r["action_candidates"]["tips"] == [] and r["action_candidates"]["case_actions"] == []
    assert "没听清" in r["message"]


def test_low_confidence_session_rejects_actions(seeded, login, person_id):
    cid = insert_case(person_id, "那个……凉", "need")
    login(seeded, "huli")
    r = seeded.post("/api/intent/sessions", json={
        "person_id": person_id, "transcript": "那个……凉", "low_confidence": True,
        "category_id": "need", "selected_case_ids": [cid], "idempotency_key": "lc1"})
    assert r.status_code == 400
    ok = seeded.post("/api/intent/sessions", json={
        "person_id": person_id, "transcript": "那个……凉", "low_confidence": True,
        "category_id": "need", "selected_case_ids": [], "idempotency_key": "lc2"})
    assert ok.status_code == 200 and ok.json()["state"] == "low_confidence"


# ── 安全门禁 ─────────────────────────────
@pytest.mark.parametrize("risk", ["胸口压得慌", "喝水呛到了", "刚才跌倒了", "正在靠近出口"])
def test_safety_hold_zero_inference(seeded, login, person_id, risk):
    insert_case(person_id, "胸口压得慌", "discomfort")
    login(seeded, "huli")
    r = seeded.post("/api/intent/match", json={"person_id": person_id, "transcript": risk}).json()
    assert r["state"] == "safety_hold" and r["escalate"] is True
    assert r["intent_candidates"] == [] and r["action_candidates"]["case_actions"] == []


def test_safety_checks_context(seeded, login, person_id):
    login(seeded, "huli")
    r = seeded.post("/api/intent/match", json={
        "person_id": person_id, "transcript": "还好", "context": "刚才摔了一下"}).json()
    assert r["state"] == "safety_hold"


# ── 只检索 confirmed：draft/retired 不参与 ─────
def test_draft_case_not_retrieved(seeded, login, person_id):
    insert_case(person_id, "那个……凉", "need", status="draft")
    login(seeded, "huli")
    r = seeded.post("/api/intent/match", json={"person_id": person_id, "transcript": "那个……凉"}).json()
    assert r["state"] == "cold_start"


def test_retired_case_not_retrieved(seeded, login, person_id):
    insert_case(person_id, "那个……凉", "need", status="retired")
    login(seeded, "huli")
    r = seeded.post("/api/intent/match", json={"person_id": person_id, "transcript": "那个……凉"}).json()
    assert r["state"] == "cold_start"


def test_unconfirmed_case_rejected_in_session(seeded, login, person_id):
    cid = insert_case(person_id, "那个……凉", "need", status="draft")
    login(seeded, "huli")
    r = seeded.post("/api/intent/sessions", json={
        "person_id": person_id, "transcript": "那个……凉", "category_id": "need",
        "selected_case_ids": [cid], "idempotency_key": "uc1"})
    assert r.status_code == 400 and "未确认" in r.json()["error"]


def test_cross_person_case_rejected(seeded, login, person_id):
    from core import db
    from core.audit import new_id, now
    conn = db.connect()
    other = new_id("p")
    conn.execute("INSERT INTO person (id,name,created_by,created_at,updated_at) VALUES (?,?,?,?,?)",
                 (other, "另一位", "test", now(), now()))
    conn.commit()
    conn.close()
    cid = insert_case(other, "那个……凉", "need")
    login(seeded, "huli")
    r = seeded.post("/api/intent/sessions", json={
        "person_id": person_id, "transcript": "那个……凉", "category_id": "need",
        "selected_case_ids": [cid], "idempotency_key": "cp1"})
    assert r.status_code == 400


# ── 动作≤2 与做法复用 ───────────────────────
def test_max_two_actions_combined(seeded, login, person_id):
    c1 = insert_case(person_id, "凉", "need", action="递外套")
    c2 = insert_case(person_id, "凉", "need", action="关窗")
    t1 = make_tip(seeded, login, person_id, "先问要不要加衣")
    login(seeded, "huli")
    r = seeded.post("/api/intent/sessions", json={
        "person_id": person_id, "transcript": "凉", "category_id": "need",
        "selected_case_ids": [c1, c2], "selected_tip_ids": [t1["tip_id"]], "idempotency_key": "mx1"})
    assert r.status_code in (400, 422)


def test_session_suggested_with_case_and_tip(seeded, login, person_id):
    cid = insert_case(person_id, "那个……凉", "need", action="递外套")
    tip = make_tip(seeded, login, person_id, "先问要不要加衣")
    login(seeded, "huli")
    r = seeded.post("/api/intent/sessions", json={
        "person_id": person_id, "transcript": "那个……凉", "category_id": "need",
        "selected_case_ids": [cid], "selected_tip_ids": [tip["tip_id"]], "idempotency_key": "sg1"})
    body = r.json()
    assert body["state"] == "suggested" and len(body["suggestions"]) == 2
    assert {s["kind"] for s in body["suggestions"]} == {"case", "tip"}


def test_unsafe_case_action_rejected(seeded, login, person_id):
    cid = insert_case(person_id, "不舒服", "discomfort", action="给她加药")
    login(seeded, "huli")
    r = seeded.post("/api/intent/sessions", json={
        "person_id": person_id, "transcript": "不舒服", "category_id": "discomfort",
        "selected_case_ids": [cid], "idempotency_key": "us1"})
    assert r.status_code == 400


# ── 幂等与依据重验 ─────────────────────────
def test_session_idempotent_and_key_conflict(seeded, login, person_id):
    login(seeded, "huli")
    body = {"person_id": person_id, "transcript": "凉", "category_id": "need",
            "selected_tip_ids": [], "selected_case_ids": [], "idempotency_key": "idem"}
    r1 = seeded.post("/api/intent/sessions", json=body).json()
    r2 = seeded.post("/api/intent/sessions", json=body).json()
    assert r1["session_id"] == r2["session_id"]
    r3 = seeded.post("/api/intent/sessions", json={**body, "transcript": "别的"})
    assert r3.status_code == 400


def test_session_replay_revalidates_case(seeded, login, person_id):
    cid = insert_case(person_id, "那个……凉", "need")
    login(seeded, "huli")
    body = {"person_id": person_id, "transcript": "那个……凉", "category_id": "need",
            "selected_case_ids": [cid], "selected_tip_ids": [], "idempotency_key": "rv1"}
    assert seeded.post("/api/intent/sessions", json=body).status_code == 200
    conn = _db()
    conn.execute("UPDATE elder_case SET status = 'retired' WHERE id = ?", (cid,))
    conn.commit()
    conn.close()
    assert seeded.post("/api/intent/sessions", json=body).status_code == 400


# ── 两类反馈与权重 ─────────────────────────
def test_action_eval_positive_weight_and_draft(seeded, login, person_id):
    cid = insert_case(person_id, "那个……凉", "need", weight=1.0)
    login(seeded, "huli")
    s = make_session(seeded, person_id, "那个……凉", category="need", selected_case_ids=[cid], key="ae1")
    r = seeded.post("/api/intent/feedback", json=fb_body(
        person_id, s["session_id"], satisfied=True, case_id=cid, idempotency_key="ae-f1")).json()
    assert r["weight_changes"] == [{"case_id": cid, "before": 1.0, "after": 2.0}]
    assert r["draft_case"]["status"] == "draft" and r["draft_case"]["weight_real"] == 0.0
    assert r["event_id"]


def test_action_eval_negative_downweight_floor_zero(seeded, login, person_id):
    cid = insert_case(person_id, "那个……凉", "need", weight=1.0)
    login(seeded, "huli")
    s = make_session(seeded, person_id, "那个……凉", category="need", selected_case_ids=[cid], key="ae2")
    r = seeded.post("/api/intent/feedback", json=fb_body(
        person_id, s["session_id"], satisfied=False, case_id=cid,
        observed_text="还是冷", idempotency_key="ae-f2")).json()
    assert r["weight_changes"][0]["after"] == 0.0
    m = seeded.post("/api/intent/match", json={"person_id": person_id, "transcript": "那个……凉"}).json()
    assert m["state"] == "cold_start"  # 降权到 0 不再作为命中


def test_intent_correction_downweights_guessed(seeded, login, person_id):
    wrong = insert_case(person_id, "那个……凉", "discomfort", weight=2.0)
    login(seeded, "huli")
    s = make_session(seeded, person_id, "那个……凉", category="discomfort", key="ic1")
    r = seeded.post("/api/intent/feedback", json=fb_body(
        person_id, s["session_id"], kind="intent_correction", guessed_category="discomfort",
        actual_category="need", observed_text="其实是想拿外套", idempotency_key="ic-f1")).json()
    assert any(w["case_id"] == wrong and w["after"] == 1.0 for w in r["weight_changes"])
    assert r["confirmed_case"]["intent_category"] == "need"


def test_feedback_requires_confirmed(seeded, login, person_id):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "凉", key="rc1")
    r = seeded.post("/api/intent/feedback", json=fb_body(person_id, s["session_id"], confirmed=False))
    assert r.status_code == 400


def test_feedback_requires_observed(seeded, login, person_id):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "凉", key="ro1")
    r = seeded.post("/api/intent/feedback", json=fb_body(person_id, s["session_id"], observed_text=" "))
    assert r.status_code == 400


def test_action_eval_requires_satisfied(seeded, login, person_id):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "凉", key="rs1")
    body = fb_body(person_id, s["session_id"])
    del body["satisfied"]
    assert seeded.post("/api/intent/feedback", json=body).status_code == 400


def test_correction_requires_actual_category(seeded, login, person_id):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "凉", key="ra1")
    body = fb_body(person_id, s["session_id"], kind="intent_correction")
    del body["actual_category"]
    assert seeded.post("/api/intent/feedback", json=body).status_code == 400


def test_feedback_readback_gate(seeded, login, person_id):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "不肯吃药", category="refusal", key="rb1")
    body = fb_body(person_id, s["session_id"], action="劝她吃降压药", idempotency_key="rb-f1")
    r = seeded.post("/api/intent/feedback", json=body)
    assert r.status_code == 409 and "药" in r.json()["error"]
    r2 = seeded.post("/api/intent/feedback", json={**body, "readback_ok": True})
    assert r2.status_code == 200


def test_feedback_idempotent_and_conflict(seeded, login, person_id):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "凉", key="fi1")
    body = fb_body(person_id, s["session_id"], idempotency_key="fi-f1")
    r1 = seeded.post("/api/intent/feedback", json=body).json()
    r2 = seeded.post("/api/intent/feedback", json=body).json()
    assert r1["feedback_id"] == r2["feedback_id"]
    r3 = seeded.post("/api/intent/feedback", json={**body, "observed_text": "别的反应"})
    assert r3.status_code == 400


def test_feedback_cross_person_session_rejected(seeded, login, person_id):
    from core import db
    from core.audit import new_id, now
    conn = db.connect()
    other = new_id("p")
    conn.execute("INSERT INTO person (id,name,created_by,created_at,updated_at) VALUES (?,?,?,?,?)",
                 (other, "另一位", "test", now(), now()))
    conn.commit()
    conn.close()
    login(seeded, "huli")
    s = make_session(seeded, person_id, "凉", key="fc1")
    r = seeded.post("/api/intent/feedback", json=fb_body(other, s["session_id"], idempotency_key="fc-f1"))
    assert r.status_code == 400


# ── 结构化记录（事件链复用）─────────────────
def test_structured_record_fields(seeded, login, person_id):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "那个……凉", category="need", confidence=0.83, key="sr1")
    r = seeded.post("/api/intent/feedback", json=fb_body(
        person_id, s["session_id"], action="递外套", observed_text="暖和了", idempotency_key="sr-f1")).json()
    conn = _db()
    ev = conn.execute("SELECT * FROM event WHERE id = ?", (r["event_id"],)).fetchone()
    ut = conn.execute("SELECT * FROM utterance WHERE id = ?", (ev["utterance_id"],)).fetchone()
    conn.close()
    assert ev["intent_id"] == "need" and ev["case_id"] and ev["confidence"] == 0.83
    assert ut["asr_text"] == "那个……凉" and ut["confidence"] == 0.83
    assert ev["status"] == "confirmed" and ev["confirmed_by"] == "huli"


# ── 案例 draft→confirm 闸 ───────────────────
def _make_draft(seeded, login, person_id, key):
    login(seeded, "huli")
    s = make_session(seeded, person_id, "那个……凉", category="need", key=key)
    r = seeded.post("/api/intent/feedback", json=fb_body(
        person_id, s["session_id"], action="递外套", observed_text="暖和了",
        idempotency_key=key + "-f")).json()
    return r["draft_case"]


def test_draft_confirm_requires_human(seeded, login, person_id):
    d = _make_draft(seeded, login, person_id, "dc1")
    r = seeded.post(f"/api/intent/cases/{d['case_id']}/confirm",
                    json={"confirmed": False, "source_updated_at": d["updated_at"]})
    assert r.status_code == 400


def test_draft_confirm_and_weight(seeded, login, person_id):
    d = _make_draft(seeded, login, person_id, "dc2")
    r = seeded.post(f"/api/intent/cases/{d['case_id']}/confirm",
                    json={"confirmed": True, "source_updated_at": d["updated_at"],
                          "action": "递外套并关窗", "outcome": "老人说暖和了"})
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert r.json()["case"]["weight_real"] == 1.0
    m = seeded.post("/api/intent/match", json={"person_id": person_id, "transcript": "那个……凉"}).json()
    assert m["state"] == "ranked"


def test_draft_confirm_stale_rejected(seeded, login, person_id):
    d = _make_draft(seeded, login, person_id, "dc3")
    r = seeded.post(f"/api/intent/cases/{d['case_id']}/confirm",
                    json={"confirmed": True, "source_updated_at": "1999-01-01T00:00:00+08:00"})
    assert r.status_code == 400 and "刷新" in r.json()["error"]


def test_draft_retire_keeps_trace(seeded, login, person_id):
    d = _make_draft(seeded, login, person_id, "dc4")
    r = seeded.post(f"/api/intent/cases/{d['case_id']}/confirm",
                    json={"confirmed": True, "source_updated_at": d["updated_at"], "retire": True})
    assert r.json()["status"] == "retired"
    conn = _db()
    row = conn.execute("SELECT status FROM elder_case WHERE id = ?", (d["case_id"],)).fetchone()
    conn.close()
    assert row["status"] == "retired"


def test_confirm_unsafe_action_rejected(seeded, login, person_id):
    d = _make_draft(seeded, login, person_id, "dc5")
    r = seeded.post(f"/api/intent/cases/{d['case_id']}/confirm",
                    json={"confirmed": True, "source_updated_at": d["updated_at"], "action": "给她加药"})
    assert r.status_code == 400


def test_cases_list_note(seeded, login, person_id):
    login(seeded, "huli")
    empty = seeded.get(f"/api/intent/persons/{person_id}/cases").json()
    assert "冷启动" in empty["note"]
    insert_case(person_id, "凉", "need")
    has = seeded.get(f"/api/intent/persons/{person_id}/cases").json()
    assert "只有已确认案例参与" in has["note"]


# ── 接手视图 Top 案例 ───────────────────────
def test_takeover_top_cases(seeded, login, person_id):
    insert_case(person_id, "那个……凉", "need", weight=3.0)
    insert_case(person_id, "想回家", "social", weight=1.0)
    login(seeded, "huli")
    tv = seeded.get(f"/api/persons/{person_id}/takeover").json()
    assert tv["top_cases"][0]["expression"] == "那个……凉"
    assert all(c["status"] == "confirmed" for c in tv["top_cases"])


# ── 沙箱意图面隔离 ─────────────────────────
@pytest.fixture()
def sandbox_env(client, tmp_path, monkeypatch):
    sb = tmp_path / "sandbox.db"
    monkeypatch.setenv("SANDBOX_DB_URL", "sqlite:///" + sb.as_posix())
    from core import sandbox, sandbox_seed
    sandbox_seed.ensure_marker()
    conn = sandbox.connect()
    try:
        sandbox_seed.seed(conn)
    finally:
        conn.close()
    return sb


def _counts(db_path):
    import sqlite3
    conn = sqlite3.connect(db_path)
    try:
        return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                for t in ("person", "elder_case", "intent_session", "case_feedback", "event", "audit")}
    finally:
        conn.close()


def test_sandbox_intent_seeded_and_isolated(seeded, login, sandbox_env, person_id):
    from core.config import db_path
    login(seeded, "huli")
    before = _counts(db_path())
    m = seeded.post("/api/sandbox/intent/match",
                    json={"person_id": "prac-he", "transcript": "不饿，不吃"}).json()
    assert m["state"] == "ranked"
    assert m["intent_candidates"][0]["category_id"] == "refusal"
    cid = m["intent_candidates"][0]["cases"][0]["case_id"]
    s = seeded.post("/api/sandbox/intent/sessions", json={
        "person_id": "prac-he", "transcript": "不饿，不吃", "category_id": "refusal",
        "selected_case_ids": [cid], "selected_tip_ids": [], "idempotency_key": "sb-is1"})
    assert s.status_code == 200, s.text
    f = seeded.post("/api/sandbox/intent/feedback", json=fb_body(
        "prac-he", s.json()["session_id"], satisfied=True, case_id=cid,
        observed_text="吃了小半碗", idempotency_key="sb-if1"))
    assert f.status_code == 200, f.text
    draft = f.json()["draft_case"]
    c = seeded.post(f"/api/sandbox/intent/cases/{draft['case_id']}/confirm",
                    json={"confirmed": True, "source_updated_at": draft["updated_at"]})
    assert c.status_code == 200
    assert _counts(db_path()) == before  # 正式库一行动没动


def test_sandbox_intent_rejects_real_person(seeded, login, sandbox_env, person_id):
    login(seeded, "huli")
    r = seeded.post("/api/sandbox/intent/match", json={"person_id": person_id, "transcript": "凉"})
    assert r.status_code == 400 and "prac-" in r.json()["error"]


def test_sandbox_intent_safety_hold(seeded, login, sandbox_env):
    login(seeded, "huli")
    r = seeded.post("/api/sandbox/intent/match",
                    json={"person_id": "prac-lin", "transcript": "胸口压得慌"}).json()
    assert r["state"] == "safety_hold" and r["intent_candidates"] == []


def test_weight_clamped_0_to_3(seeded, person_id):
    """P1-1：权重上下限——反复确认不垄断排序，一次误判也压不穿底线。"""
    from core import db
    from core.audit import new_id, now
    from modules.intent import _adjust_weight, WEIGHT_MAX
    conn = db.connect()
    try:
        cid = new_id("ec")
        conn.execute(
            "INSERT INTO elder_case (id, person_id, expression, expression_norm, intent_category, "
            "weight_real, status, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (cid, person_id, "权重测试", "权重测试", "need", 2.5, "confirmed", "huli", now(), now()))
        conn.commit()
        up = _adjust_weight(conn, cid, 1.0, "huli")
        assert up["after"] == WEIGHT_MAX
        down = _adjust_weight(conn, cid, -10.0, "huli")
        assert down["after"] == 0.0
        conn.commit()
    finally:
        conn.close()
