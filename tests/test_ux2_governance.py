"""UX2 治理批红线：模拟输入正式库拒收+检索排除、案例同文闸、小样本率不显示、
审计人读解析、首登强制改密闸、待跟进结构化、全局待复核队列。"""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from conftest import make_tip  # noqa: E402

MD = "# 翻身照护\n为卧床老人翻身时应先评估皮肤与管路，动作轻柔，每两小时一次。\n"


class FakeEmbedder:
    def available(self):
        return True

    def encode(self, texts):
        return np.array([[1.0, 0, 0] if "翻身" in t else [0, 1.0, 0] for t in texts], dtype=np.float32)


@pytest.fixture(autouse=True)
def _embed(monkeypatch):
    monkeypatch.setattr("modules.qa.get_embedder", lambda: FakeEmbedder())


def _upload(client, login, simulated="false", category="日常护理"):
    login(client, "admin")
    r = client.post("/api/admin/kb/documents",
                    data={"title": "手册", "simulated": simulated, "category": category},
                    files={"file": ("m.md", MD.encode("utf-8"), "text/markdown")})
    return r


class TestSimulatedIsolation:
    def test_formal_rejects_simulated_upload_and_ethics(self, seeded, login, monkeypatch):
        monkeypatch.setenv("ALLOW_SIMULATED_INPUT", "0")
        r = _upload(seeded, login, simulated="true")
        assert r.status_code == 400 and "正式库拒收" in r.json()["error"]
        login(seeded, "admin")
        r = seeded.post("/api/admin/ethics-reviews",
                        json={"scope": "s", "organization": "o", "conclusion": "pending", "simulated": True})
        assert r.status_code == 400 and "正式库拒收" in r.json()["error"]
        meta = seeded.get("/api/qa/meta").json()
        assert meta["simulated_allowed"] is False

    def test_simulated_doc_never_retrieved_even_confirmed(self, seeded, login, monkeypatch):
        # 测试栈允许上传 simulated；但检索层双保险排除。
        # 外部世界必须哑掉：联网偶尔真能搜到答案、对话模型也会兜底作答，
        # 不断网的话这条断言测的不是治理红线，而是"今天网通不通"。
        monkeypatch.setenv("ASSIST_LLM_ENABLED", "0")

        def _offline(*_a, **_k):
            from core import netsearch

            raise netsearch.NetUnavailable("离线测试")

        monkeypatch.setattr("core.netsearch.search_filtered", _offline)
        r = _upload(seeded, login, simulated="true")
        assert r.status_code == 200, r.text
        did = r.json()["document_id"]
        login(seeded, "admin")
        seeded.post(f"/api/admin/kb/documents/{did}/review", json={"status": "confirmed", "reviewed": True})
        login(seeded, "huli")
        a = seeded.post("/api/qa/ask", json={"question": "怎么给卧床老人翻身"}).json()
        assert a["answered"] is False

    def test_real_doc_retrieved(self, seeded, login):
        r = _upload(seeded, login, simulated="false")
        assert r.status_code == 200, r.text
        did = r.json()["document_id"]
        login(seeded, "admin")
        seeded.post(f"/api/admin/kb/documents/{did}/review", json={"status": "confirmed", "reviewed": True})
        login(seeded, "huli")
        a = seeded.post("/api/qa/ask", json={"question": "怎么给卧床老人翻身"}).json()
        assert a["answered"] is True


class TestCaseDuplicateGuard:
    def test_correction_same_text_adjusts_weight_not_insert(self, seeded, login, person_id):
        from core import db
        login(seeded, "huli")
        s = seeded.post("/api/intent/sessions", json={
            "person_id": person_id, "transcript": "那啥……凉", "category_id": "discomfort",
            "selected_tip_ids": [], "selected_case_ids": [], "idempotency_key": "ux2-d1"}).json()
        body = {"person_id": person_id, "session_id": s["session_id"], "kind": "intent_correction",
                "guessed_category": "discomfort", "actual_category": "need",
                "action": "递外套", "observed_text": "披上了", "confirmed": True, "idempotency_key": "ux2-f1"}
        r1 = seeded.post("/api/intent/feedback", json=body).json()
        assert r1["case_id"]
        s2 = seeded.post("/api/intent/sessions", json={
            "person_id": person_id, "transcript": "那啥……凉", "category_id": "discomfort",
            "selected_tip_ids": [], "selected_case_ids": [], "idempotency_key": "ux2-d2"}).json()
        body2 = {**body, "session_id": s2["session_id"], "idempotency_key": "ux2-f2"}
        r2 = seeded.post("/api/intent/feedback", json=body2).json()
        assert r2["case_id"] == r1["case_id"]  # 同文不插重复条
        conn = db.connect()
        n = conn.execute("SELECT COUNT(*) c FROM elder_case WHERE person_id=? AND status='confirmed'",
                         (person_id,)).fetchone()["c"]
        w = conn.execute("SELECT weight_real FROM elder_case WHERE id=?", (r1["case_id"],)).fetchone()["weight_real"]
        conn.close()
        assert n == 1 and w == 2.0


class TestUsageSmallSample:
    def test_rates_hidden_below_min_n(self, seeded, login, person_id):
        login(seeded, "huli")
        seeded.post("/api/intent/sessions", json={
            "person_id": person_id, "transcript": "凉", "category_id": "need",
            "selected_tip_ids": [], "selected_case_ids": [], "idempotency_key": "ux2-u1"})
        login(seeded, "admin")
        st = seeded.get("/api/admin/usage-stats").json()
        assert st["min_rate_n"] == 5
        assert st["totals"]["sessions"] == 1
        assert st["totals"]["feedback_rate"] is None
        assert st["totals"]["cold_start_rate"] is None
        assert st["days_with_data"] >= 1
        assert "confidence_missing" in st["totals"]
        assert st["definitions"]["satisfied_rate"]

    def test_no_account_dimension_still(self, seeded, login, person_id):
        login(seeded, "admin")
        st = seeded.get("/api/admin/usage-stats").json()
        blob = str(st)
        assert "huli" not in blob and "admin" not in blob.replace("require_admin", "")


class TestAuditHumanReadable:
    def test_target_resolved_and_states_cn(self, seeded, login, person_id):
        make_tip(seeded, login, person_id, "递温水放在手边")
        login(seeded, "admin")
        rows = seeded.get("/api/admin/audit").json()["audit"]
        tip_row = next(r for r in rows if r["action"] == "tip_review")
        assert "测试老人" in tip_row["target_label"] and "做法" in tip_row["target_label"]
        assert tip_row["before_label"] == "待核实" and tip_row["after_label"] == "已确认"
        assert tip_row["target_raw"].startswith("tip/")
        create_row = next(r for r in rows if r["action"] == "person_create" or r["action"] == "tip_create")
        assert create_row["target_label"]


class TestMustChangePassword:
    def test_new_account_locked_until_change(self, seeded, login):
        login(seeded, "admin")
        r = seeded.post("/api/admin/accounts", json={
            "username": "ux2new", "display_name": "新护理", "role": "caregiver", "password": "init-pass-123"})
        assert r.status_code == 200, r.text
        assert r.json()["account"]["must_change_password"] == 1
        login(seeded, "ux2new", "init-pass-123")
        assert seeded.get("/api/persons").status_code == 403
        assert seeded.get("/api/auth/me").status_code == 200
        r = seeded.post("/api/auth/password", json={"current_password": "init-pass-123", "new_password": "changed-pass-456"})
        assert r.status_code == 200, r.text
        assert seeded.get("/api/persons").status_code == 200

    def test_reset_sets_flag_again(self, seeded, login):
        login(seeded, "admin")
        accounts = seeded.get("/api/admin/accounts").json()["accounts"]
        huli = next(a for a in accounts if a["username"] == "huli")
        seeded.post(f"/api/admin/accounts/{huli['id']}/reset-password", json={"new_password": "reset-pass-789"})
        login(seeded, "huli", "reset-pass-789")
        assert seeded.get("/api/persons").status_code == 403


class TestFollowupStructured:
    def test_due_and_escalated_carry(self, seeded, login, person_id):
        login(seeded, "huli")
        r = seeded.post("/api/events/draft", json={
            "person_id": person_id, "action": "晚上不肯吃降压药", "category": "医疗",
            "followup_due": "2026-11-24", "followup_escalated": True})
        did = r.json()["draft_id"]
        seeded.post("/api/events/confirm", json={"draft_id": did, "readback_ok": True, "followup": "向医生报告"})
        ho = seeded.get(f"/api/persons/{person_id}/handover").json()
        f = ho["open_followups"][0]
        assert f["followup_due"] == "2026-11-24" and f["followup_escalated"] == 1


class TestTipsPendingQueue:
    def test_global_queue_cross_person(self, seeded, login, person_id):
        make_tip(seeded, login, person_id, " queued 做法", status="pending")
        login(seeded, "admin")
        q = seeded.get("/api/admin/tips-pending").json()
        assert q["count"] >= 1
        assert any(i["person_name"] == "测试老人" for i in q["items"])
        login(seeded, "huli")
        assert seeded.get("/api/admin/tips-pending").status_code == 403
