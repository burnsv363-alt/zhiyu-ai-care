"""S10 埋点统计红线：聚合正确 + 无账号维度（非员工考核）+ admin 闸 + 窗口过滤。"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))


def _ts(days_ago=0):
    return (datetime.now().astimezone() - timedelta(days=days_ago)).isoformat(timespec="seconds")


def _seed_stats(person_id):
    from core import db
    from core.audit import new_id
    conn = db.connect()
    acct = conn.execute("SELECT id FROM account WHERE username = 'huli'").fetchone()["id"]
    sids = []
    rows = [
        ("cold_start", 0, None, "[]", 0),
        ("ranked", 0, "need", '["ec-x"]', 0),
        ("ranked", 0, "need", "[]", 0),
        ("low_confidence", 1, None, "[]", 0),
        ("safety_hold", 0, None, "[]", 3),
        ("cold_start", 0, None, "[]", 40),
    ]
    for state, low, cat, sel, ago in rows:
        sid = new_id("is")
        sids.append(sid)
        conn.execute(
            "INSERT INTO intent_session (id, person_id, account_id, transcript, confidence, low_confidence, "
            "context, category_id, intent_detail, selected_tip_ids, selected_case_ids, state, response_json, "
            "idempotency_key, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, person_id, acct, "测试话语", 0.7, low, "", cat, "", "[]", sel, state, "{}",
             new_id("ik"), _ts(ago)))
    fb = [
        (sids[0], "action_eval", 1, None, None),
        (sids[1], "action_eval", 0, None, None),
        (sids[2], "intent_correction", None, "need", "social"),
        # UX2：分母≥5 才显示率；补足样本使各率可算（5 会话/5 反馈/3 评价/2 命中）
        (sids[3], "action_eval", 1, None, None),
        (sids[4], "intent_correction", None, "need", "social"),
        (sids[0], "action_eval", 1, None, None),
        (sids[1], "action_eval", 0, None, None),
    ]
    for sid, kind, sat, guessed, actual in fb:
        conn.execute(
            "INSERT INTO case_feedback (id, session_id, person_id, kind, guessed_category, actual_category, "
            "action, satisfied, observed_text, confirmed_by, confirmed_at, idempotency_key) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id("cf"), sid, person_id, kind, guessed, actual, "递了外套", sat, "观察", "huli",
             _ts(0), new_id("ik")))
    cases = [("confirmed", 1.0, 0), ("draft", 0.0, 0), ("confirmed", 0.0, 40), ("retired", 0.0, 40)]
    for status, w, ago in cases:
        conn.execute(
            "INSERT INTO elder_case (id, person_id, expression, expression_norm, intent_category, "
            "weight_real, status, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (new_id("ec"), person_id, "那啥……凉", "那啥凉", "need", w, status, "huli", _ts(ago), _ts(ago)))
    conn.execute(
        "INSERT INTO event (id, person_id, ts, kind, action, status, utterance_id, intent_id, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (new_id("ev"), person_id, _ts(0), "其他", "递外套", "confirmed", None, sids[0], _ts(0)))
    conn.commit()
    conn.close()
    return acct, sids


class TestUsageStats:
    def test_requires_admin(self, seeded, login, person_id):
        _seed_stats(person_id)
        login(seeded, "huli")
        assert seeded.get("/api/admin/usage-stats").status_code == 403

    def test_aggregates_correct(self, seeded, login, person_id):
        _seed_stats(person_id)
        login(seeded, "admin")
        s = seeded.get("/api/admin/usage-stats?days=7").json()
        t = s["totals"]
        assert t["sessions"] == 5 and t["structured_records"] == 1
        assert t["feedback"] == 7 and t["feedback_rate"] == 1.0
        assert t["intent_corrections"] == 2 and t["correction_rate"] == round(2 / 7, 3)
        assert t["action_evals"] == 5 and t["satisfied_rate"] == 0.6
        assert t["low_confidence"] == 1 and t["low_confidence_rate"] == 0.2
        assert t["safety_hold"] == 1 and t["cold_start"] == 1
        assert t["ranked"] == 2 and t["ranked_hit"] == 1
        assert t["ranked_hit_rate"] is None  # 分母 2 < 5 → 样本不足不显示率
        assert t["cases_created"] == 2 and t["confirm_conversion"] is None
        assert s["library"] == {"confirmed": 2, "draft": 1, "retired": 1, "zero_weight_confirmed": 1}
        assert s["week_target"] == {"target_n": 30, "sessions_in_window": 5, "met": False}
        assert len(s["by_day"]) == 2
        assert s["by_person"][0]["sessions"] == 5 and s["by_person"][0]["feedback_rate"] == 1.0
        cats = {c["category_id"]: c for c in s["by_category"]}
        assert cats["need"]["sessions"] == 2 and cats["need"]["corrections"] == 2

    def test_small_sample_rates_hidden(self, seeded, login, person_id):
        """UX2 红线：分母 <5 不显示率（n=1 不得造 100%）。"""
        from core import db
        from core.audit import new_id
        conn = db.connect()
        acct = conn.execute("SELECT id FROM account WHERE username = 'huli'").fetchone()["id"]
        sid = new_id("is")
        conn.execute(
            "INSERT INTO intent_session (id, person_id, account_id, transcript, confidence, low_confidence, "
            "context, category_id, intent_detail, selected_tip_ids, selected_case_ids, state, response_json, "
            "idempotency_key, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, person_id, acct, "凉", 0.7, 0, "", "need", "", "[]", "[]", "cold_start", "{}",
             new_id("ik"), _ts(0)))
        conn.execute(
            "INSERT INTO case_feedback (id, session_id, person_id, kind, guessed_category, actual_category, "
            "action, satisfied, observed_text, confirmed_by, confirmed_at, idempotency_key) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id("cf"), sid, person_id, "action_eval", None, None, "递外套", 1, "观察", "huli",
             _ts(0), new_id("ik")))
        conn.commit()
        conn.close()
        login(seeded, "admin")
        t = seeded.get("/api/admin/usage-stats").json()["totals"]
        assert t["sessions"] == 1 and t["feedback"] == 1
        assert t["feedback_rate"] is None and t["satisfied_rate"] is None
        assert t["cold_start_rate"] is None and t["correction_rate"] is None

    def test_no_account_dimension_redline(self, seeded, login, person_id):
        acct, sids = _seed_stats(person_id)
        login(seeded, "admin")
        body = seeded.get("/api/admin/usage-stats?days=7").text
        assert "account" not in body and "username" not in body
        assert acct not in body and "huli" not in body
        for sid in sids:
            assert sid not in body  # 会话明细也不出，只聚合

    def test_window_filter(self, seeded, login, person_id):
        _seed_stats(person_id)
        login(seeded, "admin")
        s = seeded.get("/api/admin/usage-stats?days=1").json()
        assert s["totals"]["sessions"] == 4 and s["totals"]["safety_hold"] == 0
        assert s["week_target"]["met"] is None  # 非 7 天窗口不判达标

    def test_empty_db_rates_null(self, seeded, login):
        login(seeded, "admin")
        s = seeded.get("/api/admin/usage-stats").json()
        assert s["totals"]["sessions"] == 0 and s["totals"]["feedback_rate"] is None
        assert s["week_target"]["met"] is False

    def test_report_script_marks_not_met(self, seeded, login, person_id, tmp_path):
        _seed_stats(person_id)
        import subprocess
        dbfile = tmp_path / "t.db"
        out = tmp_path / "usage.md"
        r = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "usage_report.py"),
             "--db", str(dbfile), "--out", str(out)],
            capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr
        md = out.read_text(encoding="utf-8")
        assert "未达标" in md and "≥30" in md and "不作员工考核" in md
        assert "account" not in md
