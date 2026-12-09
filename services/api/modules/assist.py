"""沟通辅助主闭环（S2 确定性流程，无模型）：
match（安全门禁→条件排序推荐）→ sessions（人勾选≤2条→有依据建议或补问）→ feedback（人核对才存）。
红线：风险线索零建议；未核实/暂停/跨人提示不可用；反馈永不自动升格；幂等重试。"""
import json
import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from core import db, llm
from core.audit import audit, new_id, now
from core.auth import get_account, require_password_changed
from core.safety import QUESTIONS, STOP_WHEN, has_injection, risk_hits, tip_unsafe
from modules import compliance

router = APIRouter(prefix="/api/assist", tags=["assist"])

LABELS = ("有帮助", "无明显变化", "更不安", "无法判断")
SAFETY_MESSAGE = ("发现身体不适或安全线索。请先保障现场安全，按机构预案联系现场专业人员；"
                  "本系统不是急救通道。")


class MatchReq(BaseModel):
    person_id: str = Field(min_length=1, max_length=64)
    observation: str = Field(min_length=1, max_length=2000)
    guess: str = Field(default="", max_length=2000)
    context: str = Field(default="", max_length=1000)


class SessionReq(BaseModel):
    person_id: str = Field(min_length=1, max_length=64)
    observation: str = Field(min_length=1, max_length=2000)
    guess: str = Field(default="", max_length=2000)
    context: str = Field(default="", max_length=1000)
    selected_tip_ids: list[str] = Field(default_factory=list, max_length=2)
    use_model: bool = False
    idempotency_key: str = Field(min_length=1, max_length=100)


class FeedbackReq(BaseModel):
    person_id: str = Field(min_length=1, max_length=64)
    session_id: str | None = None
    attempted_action: str = Field(min_length=1, max_length=2000)
    observed_text: str = Field(min_length=1, max_length=2000)
    label: str = Field(min_length=1, max_length=30)
    confirmed: bool
    idempotency_key: str = Field(min_length=1, max_length=100)


def _model_audit(conn, session_id: str, person_id: str, consent_id, status: str, latency_ms,
                 origin=None, model=None) -> None:
    conn.execute(
        "INSERT INTO model_call_audit (id, session_id, person_id, consent_id, origin, model, status, latency_ms, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (new_id("mc"), session_id, person_id, consent_id, origin, model, status, latency_ms, now()))


def _canonical(body: dict) -> str:
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _person_exists(conn, person_id: str) -> None:
    if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
        raise ValueError("请选择有效的老人档案")


def _bigrams(text: str) -> set[str]:
    clean = "".join(ch for ch in text if not ch.isspace())
    return {clean[i:i + 2] for i in range(len(clean) - 1)}


def _exclusion_flags(exclusions: str, query: str) -> list[str]:
    """排除条件按子句拆；子句整体出现在观察里才提示——保守，不替人下结论。"""
    flags = []
    for clause in exclusions.replace("；", "，").replace("、", "，").split("，"):
        clause = clause.strip()
        if len(clause) >= 2 and clause in query:
            flags.append(clause)
    return flags


def _safety_response() -> dict:
    return {"state": "safety_hold", "escalate": True, "message": SAFETY_MESSAGE,
            "candidates": [], "unavailable": [], "suggestions": [], "questions": []}


def _rank(conn, person_id: str, query: str) -> tuple[list[dict], list[dict]]:
    rows = conn.execute("SELECT * FROM tip WHERE person_id = ? ORDER BY updated_at DESC, id",
                        (person_id,)).fetchall()
    qgrams = _bigrams(query)
    candidates, unavailable = [], []
    for r in rows:
        base = {"tip_id": r["id"], "content": r["content"], "source": r["source"],
                "conditions": r["conditions"], "exclusions": r["exclusions"], "status": r["status"]}
        if r["status"] != "confirmed":
            reason = {"pending": "待人工核实，不能作为依据",
                      "paused": "已暂停，需人明确恢复后才可用",
                      "retired": "已废弃"}[r["status"]]
            unavailable.append({**base, "reason": reason})
            continue
        if tip_unsafe(r["content"]) or has_injection(r["conditions"] + r["exclusions"]):
            unavailable.append({**base, "reason": "含不可执行措辞（医疗指令/承诺/注入），已排除"})
            continue
        score = len(qgrams & _bigrams(r["content"] + r["conditions"]))
        review = conn.execute(
            "SELECT actor, created_at FROM tip_version WHERE tip_id = ? AND status = 'confirmed' "
            "ORDER BY created_at DESC, id LIMIT 1", (r["id"],)).fetchone()
        candidates.append({**base, "score": score,
                           "exclusion_flags": _exclusion_flags(r["exclusions"], query),
                           "reviewed_by": review["actor"] if review else None,
                           "reviewed_at": review["created_at"] if review else None})
    candidates.sort(key=lambda c: (-c["score"], c["tip_id"]))
    return candidates, unavailable


@router.post("/match")
def match(body: MatchReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _match(conn, body)
    finally:
        conn.close()


def _match(conn, body: MatchReq) -> dict:
    _person_exists(conn, body.person_id)
    query = body.observation + " " + body.context
    if risk_hits(query + " " + body.guess):
        return _safety_response()
    candidates, unavailable = _rank(conn, body.person_id, query)
    return {"state": "ranked", "escalate": False,
            "message": "按文本相关度排序；适用与排除条件必须由人核对，系统不判断老人内心。",
            "candidates": candidates, "unavailable": unavailable,
            "questions": [] if candidates else [QUESTIONS["before"], QUESTIONS["discomfort"]]}


@router.post("/sessions")
def create_session(body: SessionReq, account: dict = Depends(require_password_changed)) -> dict:
    return _run_session(body, account, None)


def _run_session(body: SessionReq, account: dict, transport=None, conn=None) -> dict:
    if len(body.selected_tip_ids) > 2:
        raise ValueError("最多选择两条适用于当下的提示")
    if len(set(body.selected_tip_ids)) != len(body.selected_tip_ids):
        raise ValueError("提示不能重复选择")
    own = conn is None
    if own:
        conn = db.connect()
    try:
        _person_exists(conn, body.person_id)
        canonical = _canonical(body.model_dump())
        prior = conn.execute("SELECT * FROM assist_session WHERE idempotency_key = ?",
                             (body.idempotency_key,)).fetchone()
        if prior is not None:
            stored = json.loads(prior["response_json"])
            if stored.get("_request") != canonical:
                raise ValueError("重试键已用于其他内容，请重新发起")
            # 缓存回放前重验依据与授权：依据被暂停/修改或授权撤回，旧建议不得复用。
            for src in stored.get("used_sources", []):
                t = conn.execute("SELECT status, updated_at FROM tip WHERE id = ?", (src["tip_id"],)).fetchone()
                if t is None or t["status"] != "confirmed" or t["updated_at"] != src.get("source_updated_at"):
                    raise ValueError("上次建议的依据已变化或暂停，请重新核实后发起新一轮")
            if stored.get("model", {}).get("called") and not compliance.consent_given(conn, body.person_id):
                raise ValueError("授权已变化，请重新发起")
            return {k: v for k, v in stored.items() if k != "_request"}

        out: dict = {"session_id": new_id("as"), "person_id": body.person_id,
                     "state": "probing", "escalate": False, "model_called": False,
                     "suggestions": [], "used_sources": [], "questions": [],
                     "message": "没有足够依据，不生成个性化猜测。"}
        if risk_hits(body.observation + " " + body.context + " " + body.guess):
            out.update(_safety_response())
        else:
            for tid in body.selected_tip_ids:
                row = conn.execute("SELECT * FROM tip WHERE id = ? AND person_id = ?",
                                   (tid, body.person_id)).fetchone()
                if row is None:
                    raise ValueError("只能选择当前老人的提示")
                if row["status"] != "confirmed":
                    raise ValueError("只能选择已人工核实且未暂停的提示")
                if tip_unsafe(row["content"]) or has_injection(row["conditions"] + row["exclusions"]):
                    continue
                review = conn.execute(
                    "SELECT actor, created_at FROM tip_version WHERE tip_id = ? AND status = 'confirmed' "
                    "ORDER BY created_at DESC, id LIMIT 1", (tid,)).fetchone()
                out["suggestions"].append({
                    "tip_id": tid, "text": row["content"], "basis": row["source"],
                    "conditions": row["conditions"], "exclusions": row["exclusions"],
                    "stop_when": STOP_WHEN})
                out["used_sources"].append({
                    "tip_id": tid, "source": row["source"],
                    "source_updated_at": row["updated_at"],
                    "reviewed_by": review["actor"] if review else None,
                    "reviewed_at": review["created_at"] if review else None})
            if out["suggestions"]:
                out["state"] = "suggested"
                out["message"] = "以下仅复用你选择的已核实做法，不判断老人内心。可以不采用；先核对适用和排除条件。"
            else:
                out["questions"] = [QUESTIONS["before"], QUESTIONS["discomfort"]]

        # 模型层：安全门禁之后、按人授权硬闸之内；任何结果都留审计。
        if body.use_model:
            if out["state"] == "safety_hold":
                out["model"] = {"status": "safety_hold", "used": False, "called": False}
                _model_audit(conn, out["session_id"], body.person_id, None, out["model"]["status"], None)
            else:
                consent = compliance.current_consent(conn, body.person_id)
                given = consent is not None and consent["status"] == "given"
                if not given:
                    out["model"] = {"status": "blocked_consent", "used": False, "called": False}
                    _model_audit(conn, out["session_id"], body.person_id,
                                 consent["id"] if consent else None, "blocked_consent", None)
                else:
                    status, cfg = compliance.effective_status(conn)
                    if status != "ready":
                        out["model"] = {"status": status, "used": False, "called": False}
                        _model_audit(conn, out["session_id"], body.person_id, consent["id"], status, None)
                    else:
                        person = conn.execute("SELECT name, preferred_name FROM person WHERE id = ?",
                                              (body.person_id,)).fetchone()
                        terms = [x for x in (person["name"], person["preferred_name"]) if x]
                        t0 = time.perf_counter()
                        enhanced = llm.enhance(out, body.observation, body.guess, body.context, terms,
                                               transport=transport)
                        ms = int((time.perf_counter() - t0) * 1000)
                        out.update(enhanced)
                        _model_audit(conn, out["session_id"], body.person_id, consent["id"],
                                     out["model"]["status"], ms,
                                     origin=cfg["base"] if cfg else None, model=cfg["model"] if cfg else None)
        else:
            out["model"] = {"status": "not_requested", "used": False, "called": False}

        sid = out["session_id"]
        conn.execute(
            "INSERT INTO assist_session (id, person_id, account_id, observation, guess, context, "
            "selected_tip_ids, state, response_json, idempotency_key, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (sid, body.person_id, account["id"], body.observation, body.guess, body.context,
             json.dumps(body.selected_tip_ids, ensure_ascii=False), out["state"],
             _canonical({**out, "_request": canonical}), body.idempotency_key, now()))
        audit(conn, account["username"], account["role"], "assist_session", f"assist_session/{sid}",
              None, out["state"])
        conn.commit()
        return out
    finally:
        if own:
            conn.close()


@router.post("/feedback")
def create_feedback(body: FeedbackReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _feedback(conn, body, account)
    finally:
        conn.close()


def _feedback(conn, body: FeedbackReq, account: dict) -> dict:
    if not body.confirmed:
        raise ValueError("请核对实际反应并人工确认后再保存")
    if body.label not in LABELS:
        raise ValueError("标签必须是四种当次反馈之一：" + " / ".join(LABELS))
    _person_exists(conn, body.person_id)
    if body.session_id:
        s = conn.execute("SELECT person_id FROM assist_session WHERE id = ?",
                         (body.session_id,)).fetchone()
        if s is None or s["person_id"] != body.person_id:
            raise ValueError("建议会话不属于当前老人")
    canonical = _canonical(body.model_dump())
    prior = conn.execute("SELECT * FROM feedback WHERE idempotency_key = ?",
                         (body.idempotency_key,)).fetchone()
    if prior is not None:
        stored = {"person_id": prior["person_id"], "session_id": prior["session_id"],
                  "attempted_action": prior["attempted_action"], "observed_text": prior["observed_text"],
                  "label": prior["label"], "confirmed": True, "idempotency_key": prior["idempotency_key"]}
        if _canonical(stored) != canonical:
            raise ValueError("重试键已用于其他反馈")
        return {"feedback_id": prior["id"], "status": "confirmed", "experience_updated": False}
    fid = new_id("fb")
    conn.execute(
        "INSERT INTO feedback (id, session_id, person_id, attempted_action, observed_text, label, "
        "confirmed_by, confirmed_at, idempotency_key) VALUES (?,?,?,?,?,?,?,?,?)",
        (fid, body.session_id, body.person_id, body.attempted_action, body.observed_text,
         body.label, account["username"], now(), body.idempotency_key))
    audit(conn, account["username"], account["role"], "feedback_confirm", f"feedback/{fid}", None, body.label)
    conn.commit()
    return {"feedback_id": fid, "status": "confirmed", "experience_updated": False}


@router.get("/persons/{person_id}/feedbacks")
def list_feedbacks(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _feedbacks(conn, person_id)
    finally:
        conn.close()


def _feedbacks(conn, person_id: str) -> dict:
    _person_exists(conn, person_id)
    rows = conn.execute("SELECT * FROM feedback WHERE person_id = ? ORDER BY confirmed_at DESC, id",
                        (person_id,)).fetchall()
    return {"person_id": person_id, "feedbacks": [dict(r) for r in rows],
            "note": "当次反馈留在这里，不会自动变成新的经验。"}