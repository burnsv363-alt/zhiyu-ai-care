"""S10 案例分析：漏召回挖掘/提案生成纯逻辑；只产证据不改代码。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "services" / "api"))
sys.path.insert(0, str(ROOT / "tests"))

from test_usage import _seed_stats  # noqa: E402


def _add_mining_case(person_id):
    from core import db
    from core.audit import new_id, now
    conn = db.connect()
    conn.execute(
        "INSERT INTO elder_case (id, person_id, expression, expression_norm, intent_category, "
        "weight_real, status, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (new_id("ec"), person_id, "测试话语凉", "测试话语凉", "refusal", 1.0, "confirmed", "huli", now(), now()))
    conn.commit()
    conn.close()


class TestCaseAnalysis:
    def test_mining_finds_high_sim_wrong_category(self, seeded, person_id):
        _seed_stats(person_id)
        _add_mining_case(person_id)
        from core import db
        from scripts.case_analysis import analyze, proposals, report_md
        conn = db.connect()
        try:
            a = analyze(conn, 0.5)
        finally:
            conn.close()
        # _seed_stats 含 2 条纠正；仅「测试话语」那条与 mining 案例同文构成漏召回对
        assert a["corrections"] == 2
        assert len(a["miss_pairs"]) == 2  # 两条同文纠正各构成一对证据
        p = a["miss_pairs"][0]
        assert p["case_category"] == "拒绝" and p["actual_category"] == "社交表达" and p["sim"] == 1.0
        props = proposals(a)
        assert any("expression_variants" in x for x in props)
        md = report_md(a, "test")
        assert "待用户批准后才实施" in md and "漏召回候选对" in md

    def test_no_evidence_no_structural_proposal(self, seeded, person_id):
        from core import db
        from scripts.case_analysis import analyze, proposals
        conn = db.connect()
        try:
            a = analyze(conn, 0.5)
        finally:
            conn.close()
        assert a["miss_pairs"] == []
        assert any("无足够证据" in x for x in proposals(a))
