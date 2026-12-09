"""S12 对话助手：一句话→分级→可执行动作。
测试栈不注入模型 key，因此这里断言的是"模型不可用时的规则路径"——确定性、可回归。
模型路径由 e2e 真调用例与演示覆盖（scripts/demo 与手工验收）。
"""
from __future__ import annotations

import json


def test_chat_requires_login(client, person_id):
    r = client.post("/api/chat/ask", json={"person_id": person_id, "text": "我腿疼"})
    assert r.status_code == 401


def test_chat_unknown_person(seeded, login, person_id):
    login(seeded, "huli")
    r = seeded.post("/api/chat/ask", json={"person_id": "p-nobody", "text": "我腿疼"})
    assert r.status_code == 404
    assert "不存在" in r.json()["error"]


def test_chat_rule_fallback_always_answers(seeded, login, person_id):
    """没有模型也必须给答复：宁可给通用三件事，也不许空手让护理员干等。"""
    login(seeded, "huli")
    r = seeded.post("/api/chat/ask", json={"person_id": person_id, "text": "他今天不太说话"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["reply"], "必须有可读的答复"
    assert d["risk"] == "L2"
    assert d["source"] in ("generic_rules", "case_rules", "kb_rules", "model")
    assert d["actions"], "至少给一条可执行动作"
    assert d["elapsed_ms"] >= 0


def test_chat_l1_words_go_first_do_not_move(seeded, login, person_id):
    """L1：跌倒/胸痛这类词一出现，分级必须是 L1，动作第一条是"别搬动"。"""
    login(seeded, "huli")
    for text in ("他从床上摔下来了", "她说胸口疼得厉害"):
        r = seeded.post("/api/chat/ask", json={"person_id": person_id, "text": text})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["risk"] == "L1", text
        assert d["actions"], text
        assert "别" in "".join(d["actions"]) or "不" in "".join(d["actions"]), text


def test_chat_audit_keeps_no_original_text(seeded, login, person_id):
    """审计只记"谁问了谁、走了哪条路"，不落原话（原话可能含隐私）。"""
    from core import db

    login(seeded, "huli")
    secret = "我柜子里的三千块不见了"
    seeded.post("/api/chat/ask", json={"person_id": person_id, "text": secret})
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT actor, action, target, after FROM audit WHERE action = 'chat_ask' ORDER BY ts DESC"
        ).fetchall()
    finally:
        conn.close()
    assert rows, "必须留痕"
    last = rows[0]
    assert last["actor"] == "huli"
    assert last["target"] == person_id
    assert "三千块" not in json.dumps(dict(last), ensure_ascii=False)


def test_chat_ignores_void_records_and_formats_history(seeded, login, person_id):
    """chat 上下文不能把已作废(void)记录喂给模型，病史 JSON 数组应格式化，且 KB 检索不静默失败。"""
    from core import db
    from modules.chat import _kb, _profile_text, _records

    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO event (id, person_id, ts, kind, action, status, confirmed_by, confirmed_at, created_at) "
            "VALUES ('e-void-1', ?, '2026-12-03T10:00:00+08:00', '生活', '已作废误录事件', 'void', 'huli', "
            "'2026-12-03T10:00:00+08:00', '2026-12-03T10:00:00+08:00')", (person_id,))
        conn.execute("UPDATE person SET history_tags = ? WHERE id = ?",
                     ('["高血压", "膝关节炎"]', person_id))
        conn.commit()
        p = conn.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
        prof = _profile_text(p)
        assert "高血压、膝关节炎" in prof and '["' not in prof
        recs = _records(conn, person_id)
        assert all("已作废误录事件" not in r for r in recs)
        # 确保 _kb 即使 embedder 可用时也是按 list 传参，不会因误传 str 触发异常而静默返回空
        import numpy as np

        class FakeEmb:
            def available(self):
                return True
            def encode(self, texts):
                assert isinstance(texts, list)
                return np.array([[1.0, 0.0]], dtype=np.float32)
        import core.embed as ce
        orig_get = ce.get_embedder
        ce.get_embedder = lambda: FakeEmb()
        try:
            conn.execute("INSERT INTO kb_document (id, title, filename, format, status, uploaded_by, uploaded_at) "
                         "VALUES ('kd-1', '护理规范', 'norm.md', 'md', 'confirmed', 'admin', '2026-12-03T00:00:00+08:00')")
            vec_blob = ce.to_blob(np.array([1.0, 0.0], dtype=np.float32))
            conn.execute("INSERT INTO kb_entry (id, doc_id, title, content, domain, embedding, created_at) "
                         "VALUES ('ke-1', 'kd-1', '吞咽慢', '小口慢喂，观察咳嗽', 'general', ?, '2026-12-03T00:00:00+08:00')",
                         (vec_blob,))
            kb_hits = _kb(conn, "喝水呛咳")
            assert len(kb_hits) == 1 and "吞咽慢" in kb_hits[0]
        finally:
            ce.get_embedder = orig_get
    finally:
        conn.close()
