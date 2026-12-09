"""沙箱虚构种子：练习角色与剧本（沿用旧虚构演示人物，明确标注非真实）。
幂等：已存在不覆盖；标记缺失才写，标记损坏拒绝修复（fail-closed 交给守卫）。"""
from __future__ import annotations

import json

from core import sandbox
from core.audit import now

PERSONS = [
    ("prac-lin", "林晚秋", "晚秋", "301",
     "练习场景：睡醒后坐在床沿翻旧相册，不主动说话。试着陪她看，不追问照片里是谁。"),
    ("prac-zhou", "周衡", "周叔", "302",
     "练习场景：在走廊口来回走，说想“回家”。试着不争辩、陪走一段，给两个小选择。"),
    ("prac-he", "何棠", "何姨", "303",
     "练习场景：吃饭时把餐盘推开说“不饿”。试着不劝食，只给选择，记录实际吃了什么。"),
]

TIPS = [
    ("tip-prac-lin-1", "prac-lin", "坐到她视线高度，陪她一起看相册；说不说、说哪张，都由她定。",
     "她清醒且目光停在相册上", "她合上相册或转过身，立即停止"),
    ("tip-prac-lin-2", "prac-lin", "先递一杯温水放在她手边，不催她喝，也不问“记不记得”。",
     "她坐稳且手能自己够到杯子", "她摇头或推开，就不再递"),
    ("tip-prac-zhou-1", "prac-zhou", "不争辩“家在哪”，陪他慢走一段，路上聊他以前忙的事。",
     "他步态稳且愿意有人陪", "他加快脚步或情绪激动，停下并请同事陪同"),
    ("tip-prac-zhou-2", "prac-zhou", "给两个选择：走廊椅上坐一会儿，或回屋拿件外套再走，让他挑。",
     "他愿意停下听你说完一句", "他明确拒绝选择，就陪站着，不强迫"),
    ("tip-prac-he-1", "prac-he", "不劝食；问要不要换软一点的，只给选择，不替她决定吃不吃。",
     "她清醒且能表达意愿", "她明确拒绝交流，停止并记录"),
    ("tip-prac-he-2", "prac-he", "她愿意的话，陪她吃几口她平时喜欢的；想吃就吃，想停就停。",
     "她点头或伸手接餐具", "她把餐具推开，收走餐盘不评论"),
]

EVENTS = [
    ("ev-prac-lin-1", "prac-lin", "陪看了十分钟相册，她指了一张照片笑了一下", None),
    ("ev-prac-zhou-1", "prac-zhou", "陪走两圈后自己坐回走廊椅", "下一班留意他傍晚是否再徘徊"),
    ("ev-prac-he-1", "prac-he", "换了软面条，吃了小半碗", "下一班继续记录实际进食量"),
]

# S8 虚构话语案例（表达→意图→动作→结果）：供练习意图闭环；全部 confirmed、明确标注虚构。
# UX2：扩到 24 条（导师起步量级 20-30），覆盖六类意图，供检索/冷启动/去重练习。
CASES = [
    ("ec-prac-he-1", "prac-he", "不饿，不吃", "refusal", "当下不想吃，不是针对谁",
     "不劝食；问要不要换软一点的，只给选择", "换了软面条，吃了小半碗", 2.0),
    ("ec-prac-he-2", "prac-he", "那啥……那个……凉", "discomfort", "觉得冷，想加件衣服",
     "先递外套放在她手边，不催她穿", "自己披上了，说暖和了", 1.0),
    ("ec-prac-zhou-1", "prac-zhou", "想回家，回家", "social", "想家、想回去看看",
     "不争辩家在哪，陪他慢走一段，聊以前忙的事", "陪走两圈后自己坐回走廊椅", 2.0),
    ("ec-prac-lin-1", "prac-lin", "指着照片笑", "social", "想聊照片里的人",
     "坐到她视线高度陪看，说不说、说哪张都由她定", "指了一张照片笑了一下", 1.0),
    ("ec-prac-he-3", "prac-he", "把碗推开，说不吃", "refusal", "当下不想吃",
     "收走餐盘不评论；过半小时再给一次选择", "后来喝了半碗粥", 1.0),
    ("ec-prac-he-4", "prac-he", "药片吐出来，苦", "refusal", "嫌苦不想服",
     "不强行喂；记录原话并报告护士", "护士调整服药时间后服下", 1.0),
    ("ec-prac-he-5", "prac-he", "肚子胀，不想动", "discomfort", "腹胀不适",
     "扶坐起轻揉腹部（经培训手法），报告护士评估", "排气后说舒服些", 1.0),
    ("ec-prac-he-6", "prac-he", "嘴里念叨烫", "discomfort", "食物温度高",
     "先试温再递；换温凉一点的", "慢慢吃完小半碗", 1.0),
    ("ec-prac-he-7", "prac-he", "扯领口，喘", "discomfort", "憋闷想透气",
     "扶坐起开窗通风；持续喘立即叫护士", "坐起后呼吸平稳", 2.0),
    ("ec-prac-he-8", "prac-he", "摆手，不要不要", "refusal", "拒绝当下操作",
     "停止操作，问她想先做什么", "选择先擦脸再翻身", 1.0),
    ("ec-prac-zhou-2", "prac-zhou", "我儿子呢，叫他来", "social", "想见家人",
     "不编造承诺；陪他看全家福，约定通话时间", "看完照片安静坐下", 1.0),
    ("ec-prac-zhou-3", "prac-zhou", "门口走走，走走", "social", "想活动/想出去",
     "陪他在走廊慢走，给两个目的地选择", "走一圈后愿意回屋", 1.0),
    ("ec-prac-zhou-4", "prac-zhou", "这是哪，我不认得", "emotion", "陌生环境不安",
     "不争辩；带他看自己床铺与名字牌，陪坐", "摸到床栏后放松", 1.0),
    ("ec-prac-zhou-5", "prac-zhou", "夜里喊有人", "emotion", "夜间恐惧/幻觉样表达",
     "开灯陪伴，不否定所见；报告护士记录", "陪十分钟后入睡", 1.0),
    ("ec-prac-zhou-6", "prac-zhou", "腿沉，迈不动", "discomfort", "乏力或腿不适",
     "扶坐休息不勉强走；报告护士评估", "休息后愿意短走", 1.0),
    ("ec-prac-zhou-7", "prac-zhou", "把饭扣桌上", "emotion", "烦躁发泄",
     "不呵斥；先收走餐具防烫，陪站片刻", "情绪平复后重新给餐", 1.0),
    ("ec-prac-zhou-8", "prac-zhou", "你们轮着管我", "emotion", "对照护安排不安",
     "解释今天谁负责、下一步做什么，给选择", "点头配合擦身", 1.0),
    ("ec-prac-lin-2", "prac-lin", "翻相册，停在一页", "social", "想聊那一页的人",
     "陪看那一页，听她说，不追问关系", "说了两句往事笑了", 1.0),
    ("ec-prac-lin-3", "prac-lin", "摸袖子，找什么", "need", "想找随身物件",
     "陪她一起找；找到后放在她手边", "摸到旧手帕后安静", 1.0),
    ("ec-prac-lin-4", "prac-lin", "杯子推远", "refusal", "当下不想喝",
     "不催喝；杯子留在手边，过会再问", "后来自己拿杯喝了两口", 1.0),
    ("ec-prac-lin-5", "prac-lin", "缩肩膀，抖", "discomfort", "冷或紧张",
     "递薄毯披肩；问要不要关窗", "披毯后肩膀放松", 1.0),
    ("ec-prac-lin-6", "prac-lin", "盯着门，不说话", "emotion", "等人/不安",
     "陪坐门口视线内，轻声说我在旁边", "十分钟后主动开口", 1.0),
    ("ec-prac-lin-7", "prac-lin", "揉眼睛，眯着", "discomfort", "眼干或疲劳",
     "调暗灯光；问要不要闭眼歇会", "闭眼歇后愿意继续聊", 1.0),
    ("ec-prac-lin-8", "prac-lin", "手伸向窗台", "need", "想拿窗台物件",
     "先问要哪个，替她拿或扶她够", "拿到老花镜后翻看报纸", 1.0),
]


def ensure_marker() -> None:
    mp = sandbox.marker_path()
    if mp.exists():
        return
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps({"kind": "practice-sandbox", "db_file": sandbox.sandbox_path().name},
                             ensure_ascii=False, indent=2), encoding="utf-8")


def seed(conn) -> dict:
    from modules.intent import _norm
    ts = now()
    counts = {"persons": 0, "tips": 0, "events": 0, "cases": 0}
    for pid, name, preferred, bed, note in PERSONS:
        if conn.execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone():
            continue
        conn.execute("INSERT INTO person (id,name,preferred_name,bed_no,note,created_by,created_at,updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?)", (pid, name, preferred, bed, note, "fictional-seed", ts, ts))
        counts["persons"] += 1
    for tid, pid, content, cond, excl in TIPS:
        if conn.execute("SELECT 1 FROM tip WHERE id=?", (tid,)).fetchone():
            continue
        conn.execute("INSERT INTO tip (id,person_id,content,source,conditions,exclusions,status,created_by,"
                     "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (tid, pid, content, "虚构剧本·护理员观察", cond, excl, "confirmed", "fictional-seed", ts, ts))
        conn.execute("INSERT INTO tip_version (id,tip_id,status,conditions,exclusions,note,actor,created_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     ("tv-" + tid, tid, "confirmed", cond, excl, "种子剧本复核", "虚构复核", ts))
        counts["tips"] += 1
    for eid, pid, action, followup in EVENTS:
        if conn.execute("SELECT 1 FROM event WHERE id=?", (eid,)).fetchone():
            continue
        uid = "ut-" + eid
        conn.execute("INSERT INTO utterance (id,person_id,ts,asr_text,source,account_id) VALUES (?,?,?,?,?,?)",
                     (uid, pid, ts, action, "虚构剧本", None))
        conn.execute("INSERT INTO event (id,person_id,ts,kind,action,followup,utterance_id,status,confirmed_by,"
                     "confirmed_at,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (eid, pid, ts, "其他", action, followup, uid, "confirmed", "虚构复核", ts, ts))
        counts["events"] += 1
    for cid, pid, expr, cat, detail, action, outcome, weight in CASES:
        if conn.execute("SELECT 1 FROM elder_case WHERE id=?", (cid,)).fetchone():
            continue
        conn.execute(
            "INSERT INTO elder_case (id,person_id,expression,expression_norm,intent_category,intent_detail,"
            "action,outcome,weight_real,status,confirmed_by,confirmed_at,created_by,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, pid, expr, _norm(expr), cat, detail, action, outcome, weight, "confirmed",
             "虚构复核", ts, "fictional-seed", ts, ts))
        counts["cases"] += 1
    conn.commit()
    return counts
