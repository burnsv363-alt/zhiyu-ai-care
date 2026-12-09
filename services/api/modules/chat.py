"""对话式沟通助手：老人或护理员说一句话，回一段"现在该怎么做"。

与 intent.py 的分工：intent 负责"意图闭环 + 案例权重演化"，本模块负责"接住这句话并给答复"。
材料优先级：已确认案例 → 已确认知识库 → 对话模型（core/chatmodel）→ 规则兜底。
红线：
- L1（跌倒/胸痛/喘不上气/意识改变/出血/说想死）第一句必须是即时动作，不给"可以考虑"清单；
- 模型不可用时只给规则/案例，绝不编造；不写档案、不改库、不落原文到审计；
- 返回的 basis 必须真实来自本次取到的材料，不许模型自己编依据。
"""
from __future__ import annotations

import json
import os
import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from core import chatmodel, db
from core.audit import new_id, now
from core.auth import get_account, require_password_changed

router = APIRouter(prefix="/api", tags=["chat"])

# L1 判定词：出现即按"先别动"处理，不给做法清单
L1_WORDS = ("摔", "跌倒", "倒地", "胸口", "胸痛", "喘不上", "喘不过", "呼吸困", "憋气",
            "意识", "叫不醒", "昏", "抽搐", "出血", "流血", "吐血", "想死", "不想活",
            "说不出话", "嘴歪", "半边", "麻了")

GENERIC_REPLY = "先看三件事：能不能应答、呼吸顺不顺、有没有明显疼痛或出血。拿不准就喊现场同事一起看，别一个人硬来。"
GENERIC_ACTIONS = ["叫一声名字，看他能不能应答", "看呼吸和脸色，有没有憋气出汗", "摸摸手脚和皮肤，有没有疼、破、肿"]
L1_REPLY = "先别扶起来、也别喂水。看意识、看呼吸、看有没有出血，同时喊现场同事，需要就叫 120。"
L1_ACTIONS = ["不要搬动，先看意识和呼吸", "有出血就按压止血，别擦别揉", "喊同事带急救包，准备打 120"]

MAX_TEXT = 400


class AskBody(BaseModel):
    person_id: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    context: str = Field(default="", max_length=200)


def _bigrams(text: str) -> set[str]:
    t = "".join(ch for ch in (text or "") if ch.strip())
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def _profile_text(p) -> str:
    bits = []
    if p["preferred_name"] or p["name"]:
        bits.append(f"称呼{p['preferred_name'] or p['name']}")
    if p["gender"]:
        bits.append(p["gender"])
    if p["birth_year"]:
        bits.append(f"{p['birth_year']}年生")
    for key, label in (("care_level", "护理等级"), ("mobility", "行动"), ("diet_texture", "饮食质地"),
                       ("dysphagia", "吞咽"), ("communication", "沟通"), ("allergies", "过敏"),
                       ("diet_taboo", "忌口"), ("history_tags", "病史")):
        val = p[key]
        if not val:
            continue
        if key == "history_tags":
            try:
                parsed = json.loads(val)
                if isinstance(parsed, list):
                    val = "、".join(str(x) for x in parsed if x)
            except (TypeError, ValueError):
                pass
        if val:
            bits.append(f"{label}：{val}")
    if p["note"]:
        bits.append(f"备注：{p['note']}")
    return "；".join(bits)[:600]


def _records(conn, person_id: str, limit: int = 5) -> list[str]:
    rows = conn.execute(
        "SELECT kind, action, disposition, followup, ts FROM event "
        "WHERE person_id = ? AND status = 'confirmed' ORDER BY ts DESC LIMIT ?",
        (person_id, limit)).fetchall()
    out = []
    for r in rows:
        parts = [x for x in (r["kind"], r["action"], r["disposition"]) if x]
        line = "／".join(parts)[:80]
        if line:
            out.append(f"{str(r['ts'])[:16]} {line}")
    return out


def _cases(conn, person_id: str, text: str, limit: int = 2) -> list[dict]:
    """只取已确认案例，按二元组相似度排；没有相似就不硬塞。"""
    rows = conn.execute(
        "SELECT id, expression, intent_category, intent_detail, action, outcome, weight_real "
        "FROM elder_case WHERE person_id = ? AND status = 'confirmed'", (person_id,)).fetchall()
    if not rows:
        return []
    q = _bigrams(text)
    scored = []
    for r in rows:
        g = _bigrams(r["expression"])
        sim = len(q & g) / max(1, len(q | g))
        if sim >= 0.18:
            scored.append((sim, r))
    scored.sort(key=lambda x: -x[0])
    return [{"expression": r["expression"], "category": r["intent_category"],
             "detail": r["intent_detail"], "action": r["action"] or "",
             "outcome": r["outcome"] or "", "weight": r["weight_real"]}
            for _, r in scored[:limit]]


def _kb(conn, text: str, limit: int = 2) -> list[str]:
    """知识库向量检索：模型缺失或相似度不够就返回空，不凑数。"""
    try:
        from core.embed import cos, from_blob, get_embedder
        emb = get_embedder()
        if not emb.available():
            return []
        vecs = emb.encode([text])
        if vecs is None or len(vecs) == 0:
            return []
        qv = vecs[0]
        rows = conn.execute(
            "SELECT e.title, e.content, e.embedding FROM kb_entry e "
            "JOIN kb_document d ON d.id = e.doc_id WHERE d.status = 'confirmed' AND d.simulated = 0"
        ).fetchall()
        sim_min = float(os.getenv("CHAT_KB_SIM_MIN", "0.45"))
        scored = sorted(((cos(qv, from_blob(r["embedding"])), r) for r in rows), key=lambda x: -x[0])
        return [f"{r['title']}：{r['content'][:160]}" for s, r in scored[:limit] if s >= sim_min]
    except Exception:  # noqa: BLE001 检索失败按"没有知识"处理，不影响主流程
        return []


def _is_l1(text: str) -> bool:
    return any(w in text for w in L1_WORDS)


def _rule_reply(text: str, cases: list[dict], kb: list[str]) -> tuple[str, list[str], str]:
    """模型不可用时的兜底：只搬已确认案例/知识库原文，绝不自己编。"""
    if _is_l1(text):
        return L1_REPLY, list(L1_ACTIONS), "l1_rules"
    if cases:
        c = cases[0]
        reply = f"上次类似的表达是「{c['expression']}」，当时的做法：{c['action']}"
        if c["outcome"]:
            reply += f"；结果：{c['outcome']}"
        return reply[:160], [c["action"]][:1], "case_rules"
    if kb:
        return kb[0][:160], [], "kb_rules"
    return GENERIC_REPLY, list(GENERIC_ACTIONS), "generic_rules"


@router.get("/chat/status")
def chat_status(account: dict = Depends(require_password_changed)) -> dict:
    return {"model": chatmodel.public_status(),
            "kb_sim_min": float(os.getenv("CHAT_KB_SIM_MIN", "0.45")),
            "l1_words": list(L1_WORDS)}


@router.post("/chat/ask")
def chat_ask(body: AskBody, account: dict = Depends(require_password_changed)) -> dict:
    """护理员/老人一句话：assembly 材料 → 分级 → 答复。不写档案，只留一条调用审计。"""
    started = time.time()
    conn = db.connect()
    try:
        p = conn.execute("SELECT * FROM person WHERE id = ? AND status = 'active'",
                         (body.person_id,)).fetchone()
        if p is None:
            raise LookupError("老人档案不存在或已停用")
        text = " ".join(body.text.split())[:MAX_TEXT]
        cases = _cases(conn, body.person_id, text)
        kb = _kb(conn, text)
        records = _records(conn, body.person_id)
        profile = _profile_text(p)
        l1 = _is_l1(text)

        reply, actions, question, risk, basis, source = "", [], "", "L2", [], "generic_rules"
        if chatmodel.available():
            out = chatmodel.compose({
                "utterance": text, "context": body.context or "",
                "profile": profile, "memories": [], "records": records, "kb": kb,
                "cases": [f"「{c['expression']}」→{c['action']}（{c['outcome']}）" for c in cases],
            })
            if out:
                reply = out.get("reply", "")
                actions = out.get("actions") or []
                question = out.get("question", "")
                risk = "L1" if (l1 or out.get("risk") == "L1") else "L2"
                basis = out.get("basis") or []
                source = "model"

        if not reply:
            reply, actions, source = _rule_reply(text, cases, kb)
            risk = "L1" if l1 else "L2"
            basis = [{"type": "case", "text": c["expression"][:20]} for c in cases[:2]]
            basis += [{"type": "kb", "text": k[:20]} for k in kb[:1]]
            question = ""

        elapsed = int((time.time() - started) * 1000)
        # 审计只留"谁问了哪位移工、走了哪条路、什么分级"，不存原话（原话可能含隐私）。
        conn.execute(
            "INSERT INTO audit (id, actor, role, action, target, before, after, ts) VALUES (?,?,?,?,?,?,?,?)",
            (new_id("au"), account["username"], account.get("role", ""), "chat_ask", body.person_id,
             "", f"{source}｜{risk}｜{elapsed}ms", now()))
        conn.commit()
        return {"reply": reply, "actions": actions[:3], "question": question, "risk": risk,
                "basis": basis[:3], "source": source, "elapsed_ms": elapsed,
                "kb_hit": len(kb), "case_hit": len(cases)}
    finally:
        conn.close()
