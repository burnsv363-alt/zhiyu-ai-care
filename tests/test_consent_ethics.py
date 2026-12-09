"""S9 合规闸红线：consent 分类型、监护人代签、伦理审查双闸、老人录音拒录、案例出院闸。
测试一律临时库；伦理记录用 simulated=1 虚构演示记录（正式库不得虚构）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))
sys.path.insert(0, str(ROOT / "services"))

from voice.asr.base import pcm_to_wav  # noqa: E402


def wav(ms=300):
    return pcm_to_wav(b"\x00\x00" * (16000 * ms // 1000))


def _notice(client, login):
    login(client, "admin")
    r = client.post("/api/notices", json={"version": "v-s9-test", "text": "测试告知"})
    assert r.status_code == 200, r.text
    return r.json()["notice_id"]


def _ethics(client, login, conclusion="approved", simulated=True):
    login(client, "admin")
    body = {"scope": "老人语音录音+案例库", "organization": "测试伦理委员会",
            "conclusion": conclusion, "simulated": simulated}
    if conclusion == "approved":
        body |= {"doc_no": "TEST-2026-001", "reviewed_at": "2026-11-23"}
    r = client.post("/api/admin/ethics-reviews", json=body)
    assert r.status_code == 200, r.text
    return r.json()["review_id"]


def _consent(client, login, pid, kind, status="given", notice=None, **kw):
    login(client, "admin")
    body = {"status": status, "kind": kind, "notice_version_id": notice, **kw}
    return client.post(f"/api/persons/{pid}/consent", json=body)


def _actions(client):
    from core import db
    conn = db.connect()
    try:
        return [r["action"] for r in conn.execute("SELECT action FROM audit ORDER BY rowid")]
    finally:
        conn.close()


class TestEthicsRegister:
    def test_approved_requires_doc_no_and_date(self, seeded, login):
        login(seeded, "admin")
        r = seeded.post("/api/admin/ethics-reviews",
                        json={"scope": "s", "organization": "o", "conclusion": "approved"})
        assert r.status_code == 400

    def test_register_and_list_simulated(self, seeded, login):
        eid = _ethics(seeded, login)
        login(seeded, "admin")
        rows = seeded.get("/api/admin/ethics-reviews").json()["reviews"]
        assert rows[0]["id"] == eid and rows[0]["simulated"] == 1
        assert rows[0]["conclusion"] == "approved"

    def test_requires_admin(self, seeded, login):
        login(seeded, "huli")
        r = seeded.post("/api/admin/ethics-reviews",
                        json={"scope": "s", "organization": "o", "conclusion": "pending"})
        assert r.status_code == 403
        assert seeded.get("/api/admin/ethics-reviews").status_code == 403

    def test_pending_allowed_without_doc(self, seeded, login):
        assert _ethics(seeded, login, conclusion="pending")


class TestConsentKinds:
    def test_voice_requires_ethics_binding(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        r = _consent(seeded, login, person_id, "voice", notice=nv)
        assert r.status_code == 400 and "伦理" in r.json()["error"]

    def test_voice_rejected_with_pending_ethics(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        eid = _ethics(seeded, login, conclusion="pending")
        r = _consent(seeded, login, person_id, "voice", notice=nv, ethics_review_id=eid)
        assert r.status_code == 400 and "未通过" in r.json()["error"]

    def test_voice_given_with_approved_ethics(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        eid = _ethics(seeded, login)
        r = _consent(seeded, login, person_id, "voice", notice=nv, ethics_review_id=eid)
        assert r.status_code == 200 and r.json()["kind"] == "voice"
        view = seeded.get(f"/api/persons/{person_id}/consent", params={"kind": "voice"}).json()
        assert view["current"]["status"] == "given"
        assert view["current"]["ethics_review_id"] == eid
        assert view["voice_gate"]["allowed"] is True

    def test_proxy_requires_guardian_fields(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        eid = _ethics(seeded, login)
        r = _consent(seeded, login, person_id, "voice", notice=nv,
                     ethics_review_id=eid, proxy_signed=True, guardian_name="张监护")
        assert r.status_code == 400 and "代签" in r.json()["error"]

    def test_proxy_full_fields_persisted(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        eid = _ethics(seeded, login)
        r = _consent(seeded, login, person_id, "voice", notice=nv, ethics_review_id=eid,
                     proxy_signed=True, guardian_name="张监护", guardian_relation="子女",
                     guardian_signed_at="2026-11-23T10:00:00+08:00")
        assert r.status_code == 200, r.text
        cur = seeded.get(f"/api/persons/{person_id}/consent", params={"kind": "voice"}).json()["current"]
        assert cur["proxy_signed"] == 1 and cur["guardian_name"] == "张监护"
        assert cur["guardian_relation"] == "子女" and cur["guardian_signed_at"]

    def test_kinds_isolated(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        assert _consent(seeded, login, person_id, "text", notice=nv).status_code == 200
        view = seeded.get(f"/api/persons/{person_id}/consent").json()
        assert view["kinds"]["text"] == "given" and view["kinds"]["voice"] == "not_given"
        assert view["voice_gate"]["allowed"] is False
        assert any("语音授权" in s for s in view["voice_gate"]["reasons"])
        assert any("伦理" in s for s in view["voice_gate"]["reasons"])

    def test_default_kind_text_backward_compat(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        login(seeded, "admin")
        r = seeded.post(f"/api/persons/{person_id}/consent",
                        json={"status": "given", "notice_version_id": nv})
        assert r.status_code == 200 and r.json()["kind"] == "text"


class TestElderVoiceGate:
    def test_gate_endpoint_fail_closed(self, seeded, login, person_id):
        login(seeded, "huli")
        g = seeded.get("/api/voice/elder-gate", params={"person_id": person_id}).json()
        assert g["allowed"] is False and len(g["reasons"]) == 2

    def test_refused_without_consent_and_audited(self, seeded, login, person_id):
        login(seeded, "huli")
        r = seeded.post("/api/voice/elder-transcribe",
                        data={"person_id": person_id},
                        files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 403
        assert "elder_voice_refused" in _actions(seeded)

    def test_refused_with_text_consent_only(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        _consent(seeded, login, person_id, "text", notice=nv)
        login(seeded, "huli")
        r = seeded.post("/api/voice/elder-transcribe",
                        data={"person_id": person_id},
                        files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 403

    def test_allowed_with_double_gate(self, seeded, login, person_id, monkeypatch):
        calls = []

        def fake(path, data=None, timeout=30.0):
            calls.append(path)
            return {"ok": True, "text": "我胸口压得慌", "provider": "whisper",
                    "confidence": 0.7, "low_confidence": False, "latency_ms": 100}

        monkeypatch.setattr("modules.voice._engine", fake)
        nv = _notice(seeded, login)
        eid = _ethics(seeded, login)
        _consent(seeded, login, person_id, "voice", notice=nv, ethics_review_id=eid)
        login(seeded, "huli")
        r = seeded.post("/api/voice/elder-transcribe",
                        data={"person_id": person_id},
                        files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert calls == ["/transcribe"]
        assert "elder_voice_transcribe" in _actions(seeded)

    def test_withdraw_closes_gate_immediately(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        eid = _ethics(seeded, login)
        _consent(seeded, login, person_id, "voice", notice=nv, ethics_review_id=eid)
        _consent(seeded, login, person_id, "voice", status="withdrawn")
        login(seeded, "huli")
        g = seeded.get("/api/voice/elder-gate", params={"person_id": person_id}).json()
        assert g["allowed"] is False and any("撤回" in s for s in g["reasons"])
        r = seeded.post("/api/voice/elder-transcribe",
                        data={"person_id": person_id},
                        files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 403

    def test_unknown_person_404(self, seeded, login):
        login(seeded, "huli")
        r = seeded.post("/api/voice/elder-transcribe",
                        data={"person_id": "p-nonexistent"},
                        files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 404

    def test_requires_login(self, seeded, person_id):
        r = seeded.post("/api/voice/elder-transcribe",
                        data={"person_id": person_id},
                        files={"audio": ("r.wav", wav(), "audio/wav")})
        assert r.status_code == 401


class TestCaseExportGate:
    def _cases(self, person_id):
        from core import db
        from core.audit import new_id, now
        conn = db.connect()
        for status, expr in [("confirmed", "不饿，不吃"), ("draft", "那啥……凉")]:
            conn.execute(
                "INSERT INTO elder_case (id, person_id, expression, expression_norm, intent_category, "
                "weight_real, status, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (new_id("ec"), person_id, expr, expr, "refusal",
                 1.0 if status == "confirmed" else 0.0, status, "test", now(), now()))
        conn.commit()
        conn.close()

    def test_refused_without_case_consent(self, seeded, login, person_id):
        self._cases(person_id)
        login(seeded, "admin")
        r = seeded.get(f"/api/persons/{person_id}/cases/export")
        assert r.status_code == 403 and "不出院" in r.json()["error"]

    def test_export_only_expression_and_category(self, seeded, login, person_id):
        self._cases(person_id)
        nv = _notice(seeded, login)
        _consent(seeded, login, person_id, "case", notice=nv)
        login(seeded, "admin")
        r = seeded.get(f"/api/persons/{person_id}/cases/export")
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        assert items == [{"expression": "不饿，不吃", "category": "拒绝"}]  # draft 不出院
        body = r.text
        assert "测试老人" not in body and person_id not in body
        assert "case_export" in _actions(seeded)

    def test_export_requires_admin(self, seeded, login, person_id):
        nv = _notice(seeded, login)
        _consent(seeded, login, person_id, "case", notice=nv)
        login(seeded, "huli")
        assert seeded.get(f"/api/persons/{person_id}/cases/export").status_code == 403

    def test_withdraw_case_closes_export(self, seeded, login, person_id):
        self._cases(person_id)
        nv = _notice(seeded, login)
        _consent(seeded, login, person_id, "case", notice=nv)
        _consent(seeded, login, person_id, "case", status="withdrawn")
        login(seeded, "admin")
        assert seeded.get(f"/api/persons/{person_id}/cases/export").status_code == 403
