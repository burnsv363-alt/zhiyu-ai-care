"""演示案例灌入（一次性，用户已批准）：为王阿姨/张阿姨各 10 条虚构案例。

全部标注 created_by/confirmed_by = fictional-seed，仅供演示；真实性声明须写明。
幂等：按 demo-<person>-<nn> 主键跳过已存在条目。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from core import db  # noqa: E402
from core.audit import new_id, now  # noqa: E402
from modules.intent import _norm  # noqa: E402

SEED = "fictional-seed"

CASES = [
    # 王阿姨 p-wang
    ("p-wang", "不饿，不想吃", "refusal", "不劝食；问要不要换软一点的，只给选择", "换了软面条，吃了小半碗"),
    ("p-wang", "那啥……凉", "discomfort", "先递外套放在她手边，不催她穿", "自己披上，说暖和了"),
    ("p-wang", "想回家", "social", "不争辩家在哪，陪她慢走一段，聊以前在老家的事", "走两圈后自己坐回走廊椅"),
    ("p-wang", "睡不着，翻来覆去", "discomfort", "先查冷暖与如厕需求，调暗灯光，陪坐片刻", "二十分钟后入睡"),
    ("p-wang", "头晕", "discomfort", "扶稳坐下，先不勉强走，马上报告护士", "护士到场评估，休息后缓解"),
    ("p-wang", "想吃点甜的", "need", "先查糖尿病饮食禁忌，报告护士确认后按医嘱给少量", "吃了两口，情绪变好"),
    ("p-wang", "不要你陪，走开", "refusal", "尊重当下拒绝，退开一点但保持在视线内", "几分钟后主动招手"),
    ("p-wang", "儿子怎么还不来", "emotion", "不编造承诺，说陪你等，陪她看照片", "情绪缓和，愿意说话了"),
    ("p-wang", "扶我去厕所", "need", "先扶稳慢起身，全程陪同，注意防跌倒", "如厕顺利"),
    ("p-wang", "晚上不肯吃药", "refusal", "不强行喂药，记录原话与时间，报告医生", "医生调整时间后愿意服"),
    # 张阿姨 p-zhang
    ("p-zhang", "胸口有点闷", "discomfort", "停下活动扶坐，呼叫护士，不自行给药", "护士评估后休息观察"),
    ("p-zhang", "被子太厚", "discomfort", "换成薄被，保持室温适宜", "午休安稳"),
    ("p-zhang", "不想洗脚", "refusal", "尊重拒绝，改天再试，今晚改用温水擦手", "情绪平稳"),
    ("p-zhang", "想听戏", "need", "放她熟悉的戏曲，音量小一点", "跟着哼唱，心情好"),
    ("p-zhang", "记不住事，烦", "emotion", "不纠正不追问，陪她聊眼前的事", "放松下来"),
    ("p-zhang", "腿抽筋", "discomfort", "轻揉小腿，呼叫护士评估并记录", "缓解后继续午休"),
    ("p-zhang", "外面下雨了吗", "social", "如实回答，陪她看窗外聊天气", "聊了几分钟"),
    ("p-zhang", "夜里起来乱走", "need", "夜间巡视发现，搀扶回床，检查如厕与冷暖", "回床入睡"),
    ("p-zhang", "不想起床", "refusal", "不催，先擦脸喝水，过一会再问", "半小时后自己坐起"),
    ("p-zhang", "药太苦，不吃", "refusal", "不强行喂，记录并报告护士，按医嘱调整", "改为餐后服，服下"),
]


def main() -> int:
    conn = db.connect()
    try:
        added: dict[str, int] = {}
        ts = now()
        for idx, (pid, expr, cat, action, outcome) in enumerate(CASES):
            cid = f"demo-{pid}-{idx + 1:02d}"
            if conn.execute("SELECT 1 FROM elder_case WHERE id = ?", (cid,)).fetchone():
                continue
            if not conn.execute("SELECT 1 FROM person WHERE id = ?", (pid,)).fetchone():
                print("跳过：person 不存在", pid)
                continue
            conn.execute(
                "INSERT INTO elder_case (id, person_id, expression, expression_norm, intent_category, intent_detail, "
                "action, outcome, weight_real, status, confirmed_by, confirmed_at, created_by, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (cid, pid, expr, _norm(expr), cat, "", action, outcome, 1.0, "confirmed",
                 SEED, ts, SEED, ts, ts))
            added[pid] = added.get(pid, 0) + 1
        for pid, n in added.items():
            conn.execute(
                "INSERT INTO audit (id, actor, role, action, target, before, after, ts) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (new_id("au"), SEED, "system", "demo_case_seed", f"person/{pid}", None,
                 f"虚构演示案例×{n}（真实性声明须注明）", ts))
        conn.commit()
        print("demo cases added:", added if added else "（已存在，未重复）")
        total = conn.execute("SELECT person_id, count(*) FROM elder_case WHERE created_by = ? GROUP BY person_id", (SEED,)).fetchall()
        print("demo totals:", [tuple(r) for r in total])
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())