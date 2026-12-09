"""S8 意图闭环（确定性检索，模型层未启用时的完整离线路径）：
老人话语转写 → 安全门禁 → 低置信闸 → 案例检索（只 confirmed）→ 意图候选（冷启动只给类别不硬猜）
→ 护理员选意图+动作≤2 → 结构化记录 → 两类反馈（意图纠正/动作评价）→ 案例草稿 → 人确认才入库调权。
红线：空库/无命中不硬猜；低置信不推断；draft 不检索；权重只由已确认反馈调整；幂等；关键动词回读。"""
import json
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from core import db
from core.audit import audit, new_id, now
from core.auth import get_account, require_password_changed
from core.embed import cos, get_embedder
from core.errors import ConflictError
from core.safety import KEY_VERBS, QUESTIONS, STOP_WHEN, has_injection, risk_hits, tip_unsafe
from modules import assist, events

router = APIRouter(prefix="/api/intent", tags=["intent"])

SAFETY_MESSAGE = assist.SAFETY_MESSAGE
LOW_CONF_MESSAGE = "这句话没听清（置信度低）。请确认或重录；先不推断具体意图，只给通用类别。"
COLD_MESSAGE = "还没有这位老人的已确认案例（或没有相似表达）。先不硬猜：请选一个类别，你的选择会成为第一条案例。"
RANKED_MESSAGE = "按相似表达的历史案例排序；意图与动作必须由人核对选择，系统不判断老人内心。"
MAX_CASES_PER_CATEGORY = 3
MAX_ACTIONS = 2


class MatchReq(BaseModel):
    person_id: str = Field(min_length=1, max_length=64)
    transcript: str = Field(min_length=1, max_length=2000)
    confidence: float | None = Field(default=None, ge=0, le=1)
    low_confidence: bool = False
    context: str = Field(default="", max_length=1000)


class SessionReq(BaseModel):
    person_id: str = Field(min_length=1, max_length=64)
    transcript: str = Field(min_length=1, max_length=2000)
    confidence: float | None = Field(default=None, ge=0, le=1)
    low_confidence: bool = False
    context: str = Field(default="", max_length=1000)
    category_id: str = Field(min_length=1, max_length=32)
    intent_detail: str = Field(default="", max_length=500)
    selected_tip_ids: list[str] = Field(default_factory=list, max_length=2)
    selected_case_ids: list[str] = Field(default_factory=list, max_length=2)
    idempotency_key: str = Field(min_length=1, max_length=100)


class FeedbackReq(BaseModel):
    person_id: str = Field(min_length=1, max_length=64)
    session_id: str = Field(min_length=1, max_length=64)
    kind: str = Field(pattern=r"^(intent_correction|action_eval)$")
    guessed_category: str | None = Field(default=None, max_length=32)
    actual_category: str | None = Field(default=None, max_length=32)
    intent_detail: str = Field(default="", max_length=500)
    action: str = Field(default="", max_length=1000)
    satisfied: bool | None = None
    observed_text: str = Field(min_length=1, max_length=2000)
    case_id: str | None = Field(default=None, max_length=64)
    readback_ok: bool = False
    confirmed: bool
    idempotency_key: str = Field(min_length=1, max_length=100)


class CaseConfirmReq(BaseModel):
    confirmed: bool
    source_updated_at: str = Field(min_length=1, max_length=64)
    expression: str | None = Field(default=None, min_length=1, max_length=2000)
    intent_detail: str | None = Field(default=None, max_length=500)
    action: str | None = Field(default=None, max_length=1000)
    outcome: str | None = Field(default=None, max_length=2000)
    retire: bool = False
    note: str = Field(default="", max_length=200)


def _canonical(body: dict) -> str:
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _person_exists(conn, person_id: str) -> None:
    if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
        raise ValueError("请选择有效的老人档案")


def _norm(text: str) -> str:
    return "".join(ch for ch in text if not ch.isspace() and ch not in "，。！？、；：,.!?;:")


def _bigrams(text: str) -> set[str]:
    clean = _norm(text)
    return {clean[i:i + 2] for i in range(len(clean) - 1)}


def _categories(conn) -> list[dict]:
    rows = conn.execute("SELECT * FROM intent_category ORDER BY sort_order, id").fetchall()
    return [{"category_id": r["id"], "label": r["label"], "description": r["description"]} for r in rows]


def _category_ids(conn) -> set[str]:
    return {r["id"] for r in conn.execute("SELECT id FROM intent_category")}


def _case_public(conn, row) -> dict:
    label = conn.execute("SELECT label FROM intent_category WHERE id = ?",
                         (row["intent_category"],)).fetchone()
    return {"case_id": row["id"], "person_id": row["person_id"], "expression": row["expression"],
            "intent_category": row["intent_category"],
            "category_label": label["label"] if label else row["intent_category"],
            "intent_detail": row["intent_detail"], "action": row["action"], "outcome": row["outcome"],
            "weight_real": row["weight_real"], "status": row["status"],
            "source_interaction_id": row["source_interaction_id"],
            "confirmed_by": row["confirmed_by"], "confirmed_at": row["confirmed_at"],
            "created_by": row["created_by"], "created_at": row["created_at"], "updated_at": row["updated_at"]}


def _decay(confirmed_at: str | None) -> float:
    """近期衰减：30 天半衰；未确认时间按 1（不衰减）。"""
    if not confirmed_at:
        return 1.0
    try:
        age = (datetime.now().astimezone() - datetime.fromisoformat(confirmed_at)).total_seconds() / 86400
    except ValueError:
        return 1.0
    return 1.0 / (1.0 + max(0.0, age) / 30.0)


_SYMPTOM_CHARS = frozenset("冷凉热烫饿渴疼痛痒晕困抖喘苦胀怕")


def _retrieve(conn, person_id: str, query: str) -> list[dict]:
    """只检索 confirmed；排序 = 混合相似度(bigram+本地向量, S11 §4.2) × 已确认权重 × 近期衰减。
    draft/retired 一律不参与；embedding 缺失退 bigram（离线降级，不硬猜）。"""
    rows = conn.execute(
        "SELECT * FROM elder_case WHERE person_id = ? AND status = 'confirmed' ORDER BY updated_at DESC, id",
        (person_id,)).fetchall()
    qgrams = _bigrams(query)
    qchars = {ch for ch in _norm(query) if ch in _SYMPTOM_CHARS}
    embed = get_embedder()
    qv = None
    cvecs = None
    if rows and embed.available():
        qv = embed.encode([query])[0]
        cvecs = embed.encode([
            f"{r['expression_norm'] or r['expression']} {r['intent_detail'] or ''}".strip()
            for r in rows
        ])
    scored = []
    for i, r in enumerate(rows):
        cgrams = _bigrams(r["expression_norm"] or r["expression"])
        sim = len(qgrams & cgrams) / max(1, len(qgrams))
        if qv is not None:
            vec_sim = cos(qv, cvecs[i])
            if sim == 0 and qchars:
                case_text = f"{r['expression'] or ''} {r['intent_detail'] or ''}"
                hit_chars = {ch for ch in qchars if ch in case_text}
                if hit_chars:
                    sim = min(0.85, 0.65 * len(hit_chars) / len(qchars))
            hybrid = 0.5 * sim + 0.5 * vec_sim
        else:
            vec_sim = 1.0
            hybrid = sim
        score = hybrid * max(0.0, r["weight_real"]) * _decay(r["confirmed_at"])
        scored.append({"row": r, "score": round(score, 4), "sim": round(sim, 4), "vec": round(vec_sim, 4)})
    scored.sort(key=lambda x: (-x["score"], x["row"]["id"]))
    return scored


def _safety_response() -> dict:
    return {"state": "safety_hold", "escalate": True, "message": SAFETY_MESSAGE,
            "intent_candidates": [], "action_candidates": {"tips": [], "case_actions": []},
            "unavailable": [], "questions": []}


def _generic_candidates(conn) -> list[dict]:
    return [{**c, "score": 0.0, "cases": []} for c in _categories(conn)]


def _match(conn, body: MatchReq) -> dict:
    _person_exists(conn, body.person_id)
    base = {"confidence": body.confidence, "low_confidence": body.low_confidence}
    if risk_hits(body.transcript + " " + body.context):
        return {**base, **_safety_response()}
    if body.low_confidence:
        return {**base, "state": "low_confidence", "escalate": False, "message": LOW_CONF_MESSAGE,
                "intent_candidates": _generic_candidates(conn),
                "action_candidates": {"tips": [], "case_actions": []},
                "unavailable": [], "questions": [QUESTIONS["before"], QUESTIONS["discomfort"]]}
    scored = _retrieve(conn, body.person_id, body.transcript + " " + body.context)
    hits = [s for s in scored if s["score"] > 0 and (s["sim"] > 0 or s.get("vec", 1.0) >= 0.52)]
    tips, unavailable = assist._rank(conn, body.person_id, body.transcript + " " + body.context)
    if not hits:
        return {**base, "state": "cold_start", "escalate": False, "message": COLD_MESSAGE,
                "intent_candidates": _generic_candidates(conn),
                "action_candidates": {"tips": tips, "case_actions": []},
                "unavailable": unavailable,
                "questions": [QUESTIONS["before"], QUESTIONS["discomfort"]]}
    by_cat: dict[str, dict] = {}
    case_actions = []
    seen_actions = set()
    for s in hits:
        r = s["row"]
        cat = by_cat.setdefault(r["intent_category"], {"score": 0.0, "cases": []})
        cat["score"] = max(cat["score"], s["score"])
        if len(cat["cases"]) < MAX_CASES_PER_CATEGORY:
            cat["cases"].append(_case_public(conn, r))
        if r["action"] and r["action"] not in seen_actions and not tip_unsafe(r["action"]):
            seen_actions.add(r["action"])
            case_actions.append({"case_id": r["id"], "action": r["action"],
                                 "intent_category": r["intent_category"],
                                 "expression": r["expression"], "outcome": r["outcome"],
                                 "weight_real": r["weight_real"]})
    cats = {c["category_id"]: c for c in _categories(conn)}
    intent_candidates = []
    for cid, cat in sorted(by_cat.items(), key=lambda kv: -kv[1]["score"]):
        meta = cats.get(cid, {"label": cid, "description": ""})
        intent_candidates.append({"category_id": cid, "label": meta["label"],
                                  "description": meta["description"], "score": cat["score"], "cases": cat["cases"]})
    for c in _categories(conn):
        if c["category_id"] not in by_cat:
            intent_candidates.append({**c, "score": 0.0, "cases": []})
    return {**base, "state": "ranked", "escalate": False, "message": RANKED_MESSAGE,
            "intent_candidates": intent_candidates,
            "action_candidates": {"tips": tips, "case_actions": case_actions},
            "unavailable": unavailable, "questions": []}


def _validate_actions(conn, body: SessionReq) -> tuple[list[dict], list[dict]]:
    """动作候选勾选≤2（tips+案例动作合计）；归属/已确认/安全措辞校验，沿用 S2 红线。"""
    if len(body.selected_tip_ids) + len(body.selected_case_ids) > MAX_ACTIONS:
        raise ValueError("最多选择两条适用于当下的动作")
    if len(set(body.selected_tip_ids)) != len(body.selected_tip_ids):
        raise ValueError("动作不能重复选择")
    if len(set(body.selected_case_ids)) != len(body.selected_case_ids):
        raise ValueError("案例动作不能重复选择")
    suggestions, used = [], []
    for tid in body.selected_tip_ids:
        row = conn.execute("SELECT * FROM tip WHERE id = ? AND person_id = ?",
                           (tid, body.person_id)).fetchone()
        if row is None:
            raise ValueError("只能选择当前老人的做法")
        if row["status"] != "confirmed":
            raise ValueError("只能选择已人工核实且未暂停的做法")
        if tip_unsafe(row["content"]) or has_injection(row["conditions"] + row["exclusions"]):
            raise ValueError("做法含不可执行措辞（医疗指令/承诺/注入），不能选择")
        review = conn.execute(
            "SELECT actor, created_at FROM tip_version WHERE tip_id = ? AND status = 'confirmed' "
            "ORDER BY created_at DESC, id LIMIT 1", (tid,)).fetchone()
        suggestions.append({"kind": "tip", "tip_id": tid, "text": row["content"], "basis": row["source"],
                            "conditions": row["conditions"], "exclusions": row["exclusions"],
                            "stop_when": STOP_WHEN})
        used.append({"kind": "tip", "tip_id": tid, "source_updated_at": row["updated_at"],
                     "reviewed_by": review["actor"] if review else None})
    for cid in body.selected_case_ids:
        row = conn.execute("SELECT * FROM elder_case WHERE id = ? AND person_id = ?",
                           (cid, body.person_id)).fetchone()
        if row is None:
            raise ValueError("只能选择当前老人的案例")
        if row["status"] != "confirmed":
            raise ValueError("未确认的案例不能作为依据（草稿不参与推断）")
        if not row["action"] or tip_unsafe(row["action"]):
            raise ValueError("案例动作含不可执行措辞，不能选择")
        suggestions.append({"kind": "case", "case_id": cid, "text": row["action"],
                            "basis": f"相似表达「{row['expression']}」的历史有效动作",
                            "conditions": "", "exclusions": "", "stop_when": STOP_WHEN,
                            "outcome": row["outcome"], "weight_real": row["weight_real"],
                            "confirmed_by": row["confirmed_by"]})
        used.append({"kind": "case", "case_id": cid, "source_updated_at": row["updated_at"],
                     "reviewed_by": row["confirmed_by"]})
    return suggestions, used


def _session(conn, body: SessionReq, account: dict) -> dict:
    _person_exists(conn, body.person_id)
    if body.category_id not in _category_ids(conn):
        raise ValueError("请选择有效的意图类别")
    canonical = _canonical(body.model_dump())
    prior = conn.execute("SELECT * FROM intent_session WHERE idempotency_key = ?",
                         (body.idempotency_key,)).fetchone()
    if prior is not None:
        stored = json.loads(prior["response_json"])
        if stored.get("_request") != canonical:
            raise ValueError("重试键已用于其他内容，请重新发起")
        for src in stored.get("used_sources", []):
            if src["kind"] == "tip":
                t = conn.execute("SELECT status, updated_at FROM tip WHERE id = ?", (src["tip_id"],)).fetchone()
                if t is None or t["status"] != "confirmed" or t["updated_at"] != src.get("source_updated_at"):
                    raise ValueError("上次建议的依据已变化或暂停，请重新核实后发起新一轮")
            else:
                c = conn.execute("SELECT status, updated_at FROM elder_case WHERE id = ?",
                                 (src["case_id"],)).fetchone()
                if c is None or c["status"] != "confirmed" or c["updated_at"] != src.get("source_updated_at"):
                    raise ValueError("上次引用的案例已变化或未确认，请重新发起新一轮")
        return {k: v for k, v in stored.items() if k != "_request"}

    out: dict = {"session_id": new_id("is"), "person_id": body.person_id,
                 "transcript": body.transcript, "confidence": body.confidence,
                 "low_confidence": body.low_confidence, "category_id": body.category_id,
                 "intent_detail": body.intent_detail, "state": "cold_start", "escalate": False,
                 "suggestions": [], "used_sources": [], "message": COLD_MESSAGE}
    if risk_hits(body.transcript + " " + body.context):
        out.update(_safety_response())
        out["state"] = "safety_hold"
    elif body.low_confidence:
        if body.selected_tip_ids or body.selected_case_ids:
            raise ValueError("低置信时不推断具体动作：请先确认或重录，再选动作")
        out["state"] = "low_confidence"
        out["message"] = LOW_CONF_MESSAGE
    else:
        suggestions, used = _validate_actions(conn, body)
        out["suggestions"] = suggestions
        out["used_sources"] = used
        if suggestions:
            out["state"] = "suggested"
            out["message"] = "以下仅复用你选择的已核实做法与已确认案例动作，不判断老人内心。可以不采用。"
        else:
            scored = _retrieve(conn, body.person_id, body.transcript + " " + body.context)
            out["state"] = "ranked" if any(s["score"] > 0 for s in scored) else "cold_start"
            out["message"] = RANKED_MESSAGE if out["state"] == "ranked" else COLD_MESSAGE
    sid = out["session_id"]
    conn.execute(
        "INSERT INTO intent_session (id, person_id, account_id, transcript, confidence, low_confidence, "
        "context, category_id, intent_detail, selected_tip_ids, selected_case_ids, state, response_json, "
        "idempotency_key, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (sid, body.person_id, account["id"], body.transcript, body.confidence,
         1 if body.low_confidence else 0, body.context, body.category_id, body.intent_detail,
         json.dumps(body.selected_tip_ids, ensure_ascii=False),
         json.dumps(body.selected_case_ids, ensure_ascii=False), out["state"],
         _canonical({**out, "_request": canonical}), body.idempotency_key, now()))
    audit(conn, account["username"], account["role"], "intent_session", f"intent_session/{sid}",
          None, out["state"])
    conn.commit()
    return out


WEIGHT_MAX = 3.0  # 权重上限：反复确认不垄断排序，一次误判也压不穿底线


def _adjust_weight(conn, case_id: str, delta: float, actor: str, role: str = "caregiver") -> dict | None:
    row = conn.execute("SELECT * FROM elder_case WHERE id = ?", (case_id,)).fetchone()
    if row is None or row["status"] != "confirmed":
        return None
    before = row["weight_real"]
    after = max(0.0, min(WEIGHT_MAX, before + delta))
    conn.execute("UPDATE elder_case SET weight_real = ?, updated_at = ? WHERE id = ?",
                 (after, now(), case_id))
    audit(conn, actor, role, "case_weight", f"elder_case/{case_id}", str(before), str(after))
    return {"case_id": case_id, "before": before, "after": after}


def _feedback(conn, body: FeedbackReq, account: dict) -> dict:
    if not body.confirmed:
        raise ValueError("请核对实际反应并人工确认后再保存")
    _person_exists(conn, body.person_id)
    s = conn.execute("SELECT * FROM intent_session WHERE id = ?", (body.session_id,)).fetchone()
    if s is None or s["person_id"] != body.person_id:
        raise ValueError("意图会话不属于当前老人")
    if not body.observed_text.strip():
        raise ValueError("请记录老人的实际反应")
    cats = _category_ids(conn)
    if body.kind == "intent_correction":
        if not body.actual_category or body.actual_category not in cats:
            raise ValueError("意图纠正必须选择老人实际意图类别")
        guessed = body.guessed_category or s["category_id"]
        if guessed and guessed not in cats:
            raise ValueError("系统猜测类别无效")
    else:
        if not body.action.strip():
            raise ValueError("动作评价必须记录实际执行的动作")
        if body.satisfied is None:
            raise ValueError("动作评价必须选择老人满意或不满意")
        if body.case_id:
            c = conn.execute("SELECT person_id, status FROM elder_case WHERE id = ?",
                             (body.case_id,)).fetchone()
            if c is None or c["person_id"] != body.person_id or c["status"] != "confirmed":
                raise ValueError("评价的案例不存在、不属于该老人或未确认")
    verbs = [w for w in KEY_VERBS if w in body.action]
    if verbs and not body.readback_ok:
        raise ConflictError("关键动词未回读：我记的是「" + "、".join(verbs) + "」，对吧？")

    prior = conn.execute("SELECT * FROM case_feedback WHERE idempotency_key = ?",
                         (body.idempotency_key,)).fetchone()
    if prior is not None:
        def content_key(d: dict) -> str:
            sat = d.get("satisfied")
            sat = (1 if sat else 0) if sat is not None else None
            return _canonical({k: d.get(k) for k in (
                "person_id", "session_id", "kind", "guessed_category", "actual_category",
                "action", "observed_text", "case_id")} | {"satisfied": sat})
        row_d = {k: prior[k] for k in prior.keys()}
        if content_key(row_d) != content_key(body.model_dump()):
            raise ValueError("重试键已用于其他反馈")
        return {"feedback_id": prior["id"], "kind": prior["kind"], "event_id": prior["event_id"],
                "case_id": prior["case_id"], "draft_case_id": prior["draft_case_id"],
                "status": "confirmed", "weight_changes": [], "idempotency_key": prior["idempotency_key"]}

    transcript = s["transcript"]
    confidence = s["confidence"]
    weight_changes = []
    new_case_id = None
    draft_case_id = None
    final_category = s["category_id"]

    if body.kind == "intent_correction":
        # 负例降权：相似表达下被猜错类别的已确认案例降权（只由这次已确认反馈触发）。
        qgrams = _bigrams(transcript)
        rows = conn.execute(
            "SELECT * FROM elder_case WHERE person_id = ? AND status = 'confirmed' AND intent_category = ?",
            (body.person_id, guessed)).fetchall()
        for r in rows:
            cgrams = _bigrams(r["expression_norm"] or r["expression"])
            if qgrams & cgrams:
                ch = _adjust_weight(conn, r["id"], -1.0, account["username"], account["role"])
                if ch:
                    weight_changes.append(ch)
        # 护理员明确修正 = 人审确认，直接成为 confirmed 案例（冷启动第一条即由此来）。
        # 同文闸：同老人+同表达+同类别+同动作已 confirmed → 不插重复条，改权重+1（UX2）。
        final_category = body.actual_category
        dup = conn.execute(
            "SELECT id FROM elder_case WHERE person_id = ? AND expression_norm = ? "
            "AND intent_category = ? AND action = ? AND status = 'confirmed'",
            (body.person_id, _norm(transcript), final_category, body.action)).fetchone()
        if dup is not None:
            new_case_id = dup["id"]
            ch = _adjust_weight(conn, new_case_id, 1.0, account["username"], account["role"])
            if ch:
                weight_changes.append(ch)
            audit(conn, account["username"], account["role"], "case_weight", f"elder_case/{new_case_id}",
                  None, "同文案例已存在：纠正计入权重不重复入库")
        else:
            new_case_id = new_id("ec")
            conn.execute(
                "INSERT INTO elder_case (id, person_id, expression, expression_norm, intent_category, "
                "intent_detail, action, outcome, weight_real, status, source_interaction_id, "
                "confirmed_by, confirmed_at, created_by, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (new_case_id, body.person_id, transcript, _norm(transcript), final_category,
                 body.intent_detail or s["intent_detail"], body.action, body.observed_text, 1.0,
                 "confirmed", s["id"], account["username"], now(), account["username"], now(), now()))
            audit(conn, account["username"], account["role"], "case_confirm", f"elder_case/{new_case_id}",
                  None, "意图纠正即首条确认案例")
    else:
        # 动作评价：调整本次引用案例权重（正/负例），并起草新案例草稿待人确认。
        targets = [body.case_id] if body.case_id else json.loads(s["selected_case_ids"] or "[]")
        for cid in targets:
            ch = _adjust_weight(conn, cid, 1.0 if body.satisfied else -1.0, account["username"], account["role"])
            if ch:
                weight_changes.append(ch)
        draft_case_id = new_id("ec")
        conn.execute(
            "INSERT INTO elder_case (id, person_id, expression, expression_norm, intent_category, "
            "intent_detail, action, outcome, weight_real, status, source_interaction_id, "
            "created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (draft_case_id, body.person_id, transcript, _norm(transcript), s["category_id"],
             body.intent_detail or s["intent_detail"], body.action, body.observed_text, 0.0,
             "draft", s["id"], account["username"], now(), now()))
        audit(conn, account["username"], account["role"], "case_draft", f"elder_case/{draft_case_id}",
              None, "交互草稿待人确认")

    # 结构化交互记录：复用事件链（utterance+event），带意图/案例/置信度字段。
    category_label = conn.execute("SELECT label FROM intent_category WHERE id = ?",
                                  (final_category,)).fetchone()
    eid, _uid = events.insert_record(
        conn, person_id=body.person_id, action=body.action or "（未记录具体动作）",
        kind=category_label["label"] if category_label else "其他",
        source="老人话语·意图闭环", asr_text=transcript, confidence=confidence,
        account=account, intent_id=final_category,
        case_id=new_case_id or draft_case_id or body.case_id)
    fid = new_id("cf")
    conn.execute(
        "INSERT INTO case_feedback (id, session_id, person_id, kind, guessed_category, actual_category, "
        "action, satisfied, observed_text, case_id, draft_case_id, event_id, confirmed_by, confirmed_at, "
        "idempotency_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (fid, s["id"], body.person_id, body.kind,
         guessed if body.kind == "intent_correction" else None,
         body.actual_category if body.kind == "intent_correction" else None,
         body.action, (1 if body.satisfied else 0) if body.satisfied is not None else None,
         body.observed_text, new_case_id or body.case_id, draft_case_id, eid,
         account["username"], now(), body.idempotency_key))
    audit(conn, account["username"], account["role"], "intent_feedback", f"case_feedback/{fid}",
          None, body.kind)
    conn.commit()
    result = {"feedback_id": fid, "kind": body.kind, "event_id": eid, "status": "confirmed",
              "case_id": new_case_id, "draft_case_id": draft_case_id,
              "weight_changes": weight_changes, "idempotency_key": body.idempotency_key}
    if draft_case_id:
        row = conn.execute("SELECT * FROM elder_case WHERE id = ?", (draft_case_id,)).fetchone()
        result["draft_case"] = _case_public(conn, row)
    if new_case_id:
        row = conn.execute("SELECT * FROM elder_case WHERE id = ?", (new_case_id,)).fetchone()
        result["confirmed_case"] = _case_public(conn, row)
    return result


def _confirm_case(conn, case_id: str, body: CaseConfirmReq, account: dict) -> dict:
    if not body.confirmed:
        raise ValueError("请由人核对并明确确认后才入库")
    row = conn.execute("SELECT * FROM elder_case WHERE id = ?", (case_id,)).fetchone()
    if row is None:
        raise LookupError("案例不存在")
    if body.source_updated_at != row["updated_at"]:
        raise ValueError("案例已变化，请刷新后重新核实")
    if row["status"] == "retired":
        raise ValueError("已废弃案例留痕不删，不能再确认")
    if body.retire:
        conn.execute("UPDATE elder_case SET status = 'retired', updated_at = ? WHERE id = ?",
                     (now(), case_id))
        audit(conn, account["username"], account["role"], "case_retire", f"elder_case/{case_id}",
              row["status"], "retired")
        conn.commit()
        return {"case_id": case_id, "status": "retired"}
    if row["status"] == "confirmed":
        raise ValueError("案例已确认；如需停用请选废弃")
    expression = body.expression if body.expression is not None else row["expression"]
    detail = body.intent_detail if body.intent_detail is not None else row["intent_detail"]
    action = body.action if body.action is not None else row["action"]
    outcome = body.outcome if body.outcome is not None else row["outcome"]
    if tip_unsafe(action) or has_injection(expression):
        raise ValueError("案例含不可执行措辞（医疗指令/承诺/注入），不能确认")
    conn.execute(
        "UPDATE elder_case SET expression = ?, expression_norm = ?, intent_detail = ?, action = ?, "
        "outcome = ?, weight_real = 1.0, status = 'confirmed', confirmed_by = ?, confirmed_at = ?, "
        "updated_at = ? WHERE id = ?",
        (expression, _norm(expression), detail, action, outcome,
         account["username"], now(), now(), case_id))
    audit(conn, account["username"], account["role"], "case_confirm", f"elder_case/{case_id}",
          "draft", "confirmed")
    conn.commit()
    r = conn.execute("SELECT * FROM elder_case WHERE id = ?", (case_id,)).fetchone()
    return {"case_id": case_id, "status": "confirmed", "case": _case_public(conn, r)}


def _cases(conn, person_id: str) -> dict:
    _person_exists(conn, person_id)
    rows = conn.execute("SELECT * FROM elder_case WHERE person_id = ? ORDER BY updated_at DESC, id",
                        (person_id,)).fetchall()
    items = [_case_public(conn, r) for r in rows]
    confirmed = sum(1 for i in items if i["status"] == "confirmed")
    return {"person_id": person_id, "items": items,
            "note": "只有已确认案例参与意图推断；草稿须人确认，废弃留痕不删。" if confirmed
                    else "暂无已确认案例；冷启动只给通用类别，护理员的选择会成为第一条案例。"}


@router.get("/categories")
def categories(account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return {"categories": _categories(conn)}
    finally:
        conn.close()


@router.get("/persons/{person_id}/cases")
def list_cases(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _cases(conn, person_id)
    finally:
        conn.close()


@router.post("/match")
def match(body: MatchReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _match(conn, body)
    finally:
        conn.close()


@router.post("/sessions")
def create_session(body: SessionReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _session(conn, body, account)
    finally:
        conn.close()


@router.post("/feedback")
def create_feedback(body: FeedbackReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _feedback(conn, body, account)
    finally:
        conn.close()


@router.post("/cases/{case_id}/confirm")
def confirm_case(case_id: str, body: CaseConfirmReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _confirm_case(conn, case_id, body, account)
    finally:
        conn.close()
