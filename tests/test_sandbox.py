"""S6 沙箱与接手视图红线：fail-closed 隔离、不碰真实库、草稿面互不可见、模型硬关、无评分排名。"""
import json

import pytest

from conftest import PASSWORD, make_tip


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
                for t in ("person", "tip", "event", "audit", "assist_session", "feedback", "model_call_audit")}
    finally:
        conn.close()


class TestIsolation:
    def test_missing_marker_fail_closed(self, seeded, login, tmp_path, monkeypatch):
        monkeypatch.setenv("SANDBOX_DB_URL", "sqlite:///" + (tmp_path / "nomarker.db").as_posix())
        login(seeded, "huli")
        r = seeded.get("/api/sandbox/persons")
        assert r.status_code == 400 and "标记" in r.json()["error"]

    def test_wrong_marker_kind_fail_closed(self, seeded, login, tmp_path, monkeypatch):
        sb = tmp_path / "sandbox.db"
        monkeypatch.setenv("SANDBOX_DB_URL", "sqlite:///" + sb.as_posix())
        (tmp_path / "sandbox.marker.json").write_text(json.dumps({"kind": "fiction-demo", "db_file": "sandbox.db"}))
        login(seeded, "huli")
        assert seeded.get("/api/sandbox/persons").status_code == 400

    def test_marker_db_mismatch_fail_closed(self, seeded, login, tmp_path, monkeypatch):
        sb = tmp_path / "sandbox.db"
        monkeypatch.setenv("SANDBOX_DB_URL", "sqlite:///" + sb.as_posix())
        (tmp_path / "sandbox.marker.json").write_text(json.dumps({"kind": "practice-sandbox", "db_file": "other.db"}))
        login(seeded, "huli")
        assert seeded.get("/api/sandbox/persons").status_code == 400

    def test_same_file_as_formal_rejected(self, seeded, login, monkeypatch):
        from core.config import db_path
        monkeypatch.setenv("SANDBOX_DB_URL", "sqlite:///" + db_path().as_posix())
        login(seeded, "huli")
        r = seeded.get("/api/sandbox/persons")
        assert r.status_code == 400 and "同一个文件" in r.json()["error"]

    def test_real_person_id_rejected_in_sandbox(self, seeded, login, sandbox_env, person_id):
        login(seeded, "huli")
        r = seeded.post("/api/sandbox/assist/match",
                        json={"person_id": person_id, "observation": "不肯吃饭"})
        assert r.status_code == 400 and "prac-" in r.json()["error"]

    def test_prac_id_rejected_in_real_routes(self, seeded, login, sandbox_env):
        login(seeded, "huli")
        r = seeded.post("/api/assist/match", json={"person_id": "prac-lin", "observation": "不肯吃饭"})
        assert r.status_code == 400  # 正式库无此档案

    def test_sandbox_ops_never_touch_formal(self, seeded, login, sandbox_env, person_id):
        from core.config import db_path
        login(seeded, "huli")
        before = _counts(db_path())
        r = seeded.post("/api/sandbox/assist/match",
                        json={"person_id": "prac-he", "observation": "把餐盘推开说不饿"})
        assert r.status_code == 200 and r.json()["state"] == "ranked"
        tip_id = r.json()["candidates"][0]["tip_id"]
        r = seeded.post("/api/sandbox/assist/sessions", json={
            "person_id": "prac-he", "observation": "把餐盘推开说不饿",
            "selected_tip_ids": [tip_id], "use_model": True, "idempotency_key": "sb-1"})
        assert r.status_code == 200, r.text
        sid = r.json()["session_id"]
        assert r.json()["model_called"] is False
        assert r.json()["model"]["status"] == "not_requested"  # 请求了也硬关
        r = seeded.post("/api/sandbox/assist/feedback", json={
            "person_id": "prac-he", "session_id": sid, "attempted_action": "给了软面条选择",
            "observed_text": "吃了小半碗", "label": "有帮助", "confirmed": True, "idempotency_key": "sb-f1"})
        assert r.status_code == 200
        r = seeded.post("/api/sandbox/events/draft", json={"person_id": "prac-he", "action": "练习记录：吃了半碗"})
        draft_id = r.json()["draft_id"]
        r = seeded.post("/api/sandbox/events/confirm", json={"draft_id": draft_id, "readback_ok": True})
        assert r.status_code == 200, r.text
        assert _counts(db_path()) == before  # 正式库一行动没动

    def test_cross_surface_draft_invisible(self, seeded, login, sandbox_env, person_id):
        login(seeded, "huli")
        r = seeded.post("/api/sandbox/events/draft", json={"person_id": "prac-lin", "action": "陪看相册"})
        sb_draft = r.json()["draft_id"]
        r = seeded.post("/api/events/confirm", json={"draft_id": sb_draft})
        assert r.status_code == 404  # 正式面看不见沙箱草稿
        r = seeded.post("/api/events/draft", json={"person_id": person_id, "action": "正式面草稿"})
        real_draft = r.json()["draft_id"]
        r = seeded.post("/api/sandbox/events/confirm", json={"draft_id": real_draft})
        assert r.status_code == 404
        r = seeded.get(f"/api/persons/{person_id}/events").json()
        assert all(d["draft_id"] != sb_draft for d in r["drafts"])

    def test_sandbox_requires_login(self, client, sandbox_env):
        assert client.get("/api/sandbox/persons").status_code == 401

    def test_practitioner_stub_cannot_login(self, seeded, login, sandbox_env):
        import sqlite3
        from core.config import db_path
        from core.security import verify_password
        login(seeded, "huli")
        r = seeded.post("/api/sandbox/assist/sessions", json={
            "person_id": "prac-lin", "observation": "翻相册不说话",
            "selected_tip_ids": [], "idempotency_key": "stub-1"})
        assert r.status_code == 200, r.text
        sb = sqlite3.connect(sandbox_env)
        stub = sb.execute("SELECT password_hash FROM account WHERE username='huli'").fetchone()[0]
        sb.close()
        fm = sqlite3.connect(db_path())
        real = fm.execute("SELECT password_hash FROM account WHERE username='huli'").fetchone()[0]
        fm.close()
        assert stub != real  # 凭证不过界
        assert not verify_password(stub, PASSWORD)  # 沙箱库不能用来登录


class TestPracticeFlow:
    def test_full_practice_loop_and_log_no_scores(self, seeded, login, sandbox_env):
        login(seeded, "huli")
        r = seeded.post("/api/sandbox/assist/match",
                        json={"person_id": "prac-zhou", "observation": "在走廊来回走说想回家"})
        assert r.json()["state"] == "ranked" and r.json()["candidates"]
        tip_id = r.json()["candidates"][0]["tip_id"]
        r = seeded.post("/api/sandbox/assist/sessions", json={
            "person_id": "prac-zhou", "observation": "在走廊来回走说想回家",
            "selected_tip_ids": [tip_id], "idempotency_key": "p1"})
        sid = r.json()["session_id"]
        assert r.json()["state"] == "suggested"
        seeded.post("/api/sandbox/assist/feedback", json={
            "person_id": "prac-zhou", "session_id": sid, "attempted_action": "陪走一段",
            "observed_text": "坐回走廊椅", "label": "有帮助", "confirmed": True, "idempotency_key": "p2"})
        log = seeded.get("/api/sandbox/practice-log").json()
        assert log["items"] and log["items"][0]["session_id"] == sid
        assert log["items"][0]["feedbacks"][0]["label"] == "有帮助"
        blob = json.dumps(log["items"], ensure_ascii=False)
        for banned in ("score", "rank", "评分", "排名", "grade"):
            assert banned not in blob
        assert "不打分" in log["note"]

    def test_sandbox_safety_hold(self, seeded, login, sandbox_env):
        login(seeded, "huli")
        r = seeded.post("/api/sandbox/assist/match",
                        json={"person_id": "prac-lin", "observation": "说胸口压得慌"})
        assert r.json()["state"] == "safety_hold" and r.json()["candidates"] == []

    def test_sandbox_record_and_handover(self, seeded, login, sandbox_env):
        login(seeded, "huli")
        ho = seeded.get("/api/sandbox/persons/prac-zhou/handover").json()
        assert ho["open_followups"]  # 种子留了待跟进供练习
        eid = ho["open_followups"][0]["event_id"]
        r = seeded.post("/api/sandbox/handover/claim", json={"event_id": eid})
        assert r.status_code == 200 and r.json()["claimed_by"] == "huli"
        r = seeded.post(f"/api/sandbox/followups/{eid}/close", json={"note": "练习办结"})
        assert r.status_code == 200
        ho = seeded.get("/api/sandbox/persons/prac-zhou/handover").json()
        assert ho["open_followups"] == [] and ho["closed_followups"][0]["closed_by"] == "huli"

    def test_seed_idempotent(self, sandbox_env):
        from core import sandbox, sandbox_seed
        conn = sandbox.connect()
        try:
            counts = sandbox_seed.seed(conn)
        finally:
            conn.close()
        assert counts == {"persons": 0, "tips": 0, "events": 0, "cases": 0}


class TestTakeover:
    def test_real_takeover_consolidates(self, seeded, login, person_id):
        tip = make_tip(seeded, login, person_id, "陪着坐一会儿，先不说话")
        login(seeded, "huli")
        seeded.post("/api/events/draft", json={"person_id": person_id, "action": "午饭吃了半碗",
                                               "followup": "下一班继续观察"})
        # 上一条草稿未确认不会进接手视图；先确认一条
        r = seeded.post("/api/events/draft", json={"person_id": person_id, "action": "晚饭愿意喝粥"})
        seeded.post("/api/events/confirm", json={"draft_id": r.json()["draft_id"], "readback_ok": True})
        login(seeded, "huli")
        tv = seeded.get(f"/api/persons/{person_id}/takeover").json()
        assert tv["person"]["id"] == person_id
        assert any(t["tip_id"] == tip["tip_id"] and t["conditions"] for t in tv["verified_tips"])
        assert tv["verified_tips"][0]["stop_when"]
        assert any(e["action"] == "晚饭愿意喝粥" for e in tv["events"])
        assert "重新核对" in tv["policy"]

    def test_sandbox_takeover_fictional(self, seeded, login, sandbox_env):
        login(seeded, "huli")
        tv = seeded.get("/api/sandbox/persons/prac-lin/takeover").json()
        assert tv["person"]["name"] == "林晚秋"
        # UX 批去重契约：与已确认案例动作同源的做法并入案例库，顶部卡不重复列
        assert [t["tip_id"] for t in tv["verified_tips"]] == ["tip-prac-lin-2"]
        assert any(c["case_id"] == "ec-prac-lin-1" for c in tv["top_cases"])
        assert "不重复列" in tv["policy"]
        assert tv["events"] and tv["verified_tips"][0]["reviewed_by"] == "虚构复核"

    def test_takeover_requires_login(self, client, person_id):
        assert client.get(f"/api/persons/{person_id}/takeover").status_code == 401
