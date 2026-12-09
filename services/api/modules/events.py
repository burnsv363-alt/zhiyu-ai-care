"""S3 事件记录与清单式交接。
红线：草稿不落库（内存+TTL）；确认是登录者的动作；关键动词必须回读；
纠错作废旧条不删；办结/认领留痕且不改原记录；交接只给已确认内容。
S6：函数注入连接源与草稿面（real/sandbox），沙箱草稿与正式草稿互不可见。"""
import json
import os
import threading
import time

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from core import db
from core.audit import audit, new_id, now
from core.auth import get_account, require_password_changed
from core.errors import ConflictError
from core.safety import KEY_VERBS, alert_hits, risk_hits

router = APIRouter(prefix="/api", tags=["events"])

DRAFTS: dict[str, dict] = {}
_CONFIRMED: dict[str, dict] = {}
_LOCK = threading.Lock()


def _ttl() -> float:
    return float(os.environ.get("DRAFT_TTL_SEC", "1800"))


def _gc() -> None:
    cutoff = time.time() - _ttl()
    for store in (DRAFTS, _CONFIRMED):
        for k in [k for k, v in store.items() if v["_ts"] < cutoff]:
            store.pop(k, None)


def _person_exists(conn, person_id: str) -> None:
    if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
        raise ValueError("请选择有效的老人档案")


class DraftReq(BaseModel):
    person_id: str = Field(min_length=1, max_length=64)
    action: str = Field(min_length=1, max_length=1000)
    kind: str = Field(default="其他", max_length=32)
    category: str = Field(default="其他", pattern=r"^(医疗|生活|情绪|其他)$")
    source: str = Field(default="护理员文字记录", max_length=64)
    asr_text: str | None = Field(default=None, max_length=1000)
    confidence: float | None = Field(default=None, ge=0, le=1)
    followup_due: str | None = Field(default=None, max_length=10)
    followup_escalated: bool = False


class ConfirmReq(BaseModel):
    draft_id: str = Field(min_length=1, max_length=64)
    readback_ok: bool = False
    edits: dict | None = None
    followup: str | None = Field(default=None, max_length=500)


class ReviseReq(BaseModel):
    action: str = Field(min_length=1, max_length=1000)
    kind: str | None = Field(default=None, max_length=32)
    category: str | None = Field(default=None, pattern=r"^(医疗|生活|情绪|其他)$")
    followup: str | None = Field(default=None, max_length=500)


class CloseReq(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class ClaimReq(BaseModel):
    event_id: str = Field(min_length=1, max_length=64)


@router.post("/events/draft")
def make_draft(body: DraftReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _draft(conn, body, account, "real")
    finally:
        conn.close()


def _draft(conn, body: DraftReq, account: dict, surface: str) -> dict:
    _person_exists(conn, body.person_id)
    _gc()
    verbs = [w for w in KEY_VERBS if w in body.action]
    draft_id = new_id("d")
    with _LOCK:
        DRAFTS[draft_id] = {
            "_ts": time.time(), "_surface": surface, "person_id": body.person_id, "kind": body.kind,
            "category": body.category,
            "action": body.action, "raw_text": body.action, "source": body.source,
            "asr_text": body.asr_text, "confidence": body.confidence,
            "followup_due": body.followup_due, "followup_escalated": body.followup_escalated,
            "readback": {"needed": bool(verbs), "verbs": verbs,
                         "question": ("我记的是「" + "、".join(verbs) + "」，对吧？") if verbs else ""},
            "risk": risk_hits(body.action),
        }
    card = {k: v for k, v in DRAFTS[draft_id].items() if k not in ("_ts", "_surface")}
    return {"draft_id": draft_id, "card": card}


@router.post("/events/confirm")
def confirm(body: ConfirmReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _confirm(conn, body, account, "real")
    finally:
        conn.close()


def insert_record(conn, *, person_id: str, action: str, kind: str, source: str, asr_text: str,
                  confidence, account: dict, intent_id=None, case_id=None, followup=None,
                  category: str = "其他", followup_due=None,
                  followup_escalated: bool = False) -> tuple[str, str]:
    """已确认交互记录落库（utterance+event 链）；S8 意图反馈复用，带意图/案例/置信度字段。
    调用方必须已完成人工确认与关键动词回读；这里只写库+审计，不做判断。
    预警=alert_words 命中（标红置顶提示），确定性计算，不替代安全门禁。"""
    uid = new_id("u")
    conn.execute(
        "INSERT INTO utterance (id, person_id, ts, asr_text, source, account_id, confidence) "
        "VALUES (?,?,?,?,?,?,?)",
        (uid, person_id, now(), asr_text, source, account["id"], confidence))
    eid = new_id("e")
    hits = alert_hits(action)
    conn.execute(
        "INSERT INTO event (id, person_id, ts, kind, action, followup, utterance_id, status, "
        "confirmed_by, confirmed_at, created_at, intent_id, case_id, confidence, "
        "category, alert, alert_words, followup_due, followup_escalated) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (eid, person_id, now(), kind, action, followup, uid, "confirmed",
         account["username"], now(), now(), intent_id, case_id, confidence,
         category, 1 if hits else 0, json.dumps(hits, ensure_ascii=False),
         followup_due, 1 if followup_escalated else 0))
    audit(conn, account["username"], account["role"], "event_confirm", f"event/{eid}", None, action[:80])
    return eid, uid


def _confirm(conn, body: ConfirmReq, account: dict, surface: str) -> dict:
    _gc()
    with _LOCK:
        cached = _CONFIRMED.get(body.draft_id)
        if cached and cached["_surface"] == surface:
            return {k: v for k, v in cached.items() if k not in ("_ts", "_surface")}
        draft = DRAFTS.get(body.draft_id)
        if draft is None or draft["_surface"] != surface:
            raise LookupError("草稿不存在或已超时作废")
        if draft["readback"]["needed"] and not body.readback_ok:
            raise ConflictError("关键动词未回读：" + draft["readback"]["question"])
        action = ((body.edits or {}).get("action") or draft["action"]).strip()
        if not action:
            raise ValueError("记录内容不能为空")
        eid, _uid = insert_record(
            conn, person_id=draft["person_id"], action=action, kind=draft["kind"],
            source=draft["source"], asr_text=draft.get("asr_text") or draft["raw_text"],
            confidence=draft.get("confidence"), account=account, followup=body.followup,
            category=draft.get("category") or "其他",
            followup_due=draft.get("followup_due"),
            followup_escalated=bool(draft.get("followup_escalated")))
        conn.commit()
        DRAFTS.pop(body.draft_id, None)
        result = {"event_id": eid, "action": action, "confirmed_by": account["username"],
                  "confirmed_at": now(), "person_id": draft["person_id"], "risk": draft["risk"],
                  "_ts": time.time(), "_surface": surface}
        _CONFIRMED[body.draft_id] = result
        return {k: v for k, v in result.items() if k not in ("_ts", "_surface")}


@router.post("/events/{event_id}/revise")
def revise(event_id: str, body: ReviseReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _revise(conn, event_id, body, account)
    finally:
        conn.close()


def _revise(conn, event_id: str, body: ReviseReq, account: dict) -> dict:
    row = conn.execute("SELECT * FROM event WHERE id = ?", (event_id,)).fetchone()
    if row is None:
        raise LookupError("事件不存在")
    if row["status"] != "confirmed":
        raise ValueError("只能改已确认的记录")
    new_eid = new_id("e")
    hits = alert_hits(body.action)
    conn.execute(
        "INSERT INTO event (id, person_id, ts, kind, action, disposition, followup, utterance_id, "
        "status, corrects_id, confirmed_by, confirmed_at, created_at, category, alert, alert_words, "
        "followup_due, followup_escalated, intent_id, case_id, confidence) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (new_eid, row["person_id"], row["ts"], body.kind or row["kind"], body.action,
         row["disposition"], body.followup if body.followup is not None else row["followup"],
         row["utterance_id"], "confirmed", event_id, account["username"], now(), now(),
         body.category or row["category"], 1 if hits else 0, json.dumps(hits, ensure_ascii=False),
         row["followup_due"], row["followup_escalated"], row["intent_id"], row["case_id"], row["confidence"]))
    conn.execute("UPDATE event SET status = 'void' WHERE id = ?", (event_id,))
    audit(conn, account["username"], account["role"], "event_revise", f"event/{event_id}",
          row["action"], body.action)
    audit(conn, account["username"], account["role"], "event_confirm", f"event/{new_eid}", None, body.action[:80])
    conn.commit()
    return {"old_event_id": event_id, "event_id": new_eid, "before": row["action"],
            "after": body.action, "corrected_by": account["username"]}


def _event_public(row) -> dict:
    return {"id": row["id"], "person_id": row["person_id"], "ts": row["ts"], "kind": row["kind"],
            "action": row["action"], "disposition": row["disposition"], "followup": row["followup"],
            "status": row["status"], "corrects_id": row["corrects_id"],
            "confirmed_by": row["confirmed_by"], "confirmed_at": row["confirmed_at"],
            "intent_id": row["intent_id"], "case_id": row["case_id"], "confidence": row["confidence"],
            "category": row["category"], "alert": row["alert"],
            "alert_words": json.loads(row["alert_words"] or "[]"),
            "followup_due": row["followup_due"], "followup_escalated": row["followup_escalated"]}


@router.get("/persons/{person_id}/events")
def list_events(person_id: str, account: dict = Depends(require_password_changed),
                date: str | None = Query(default=None)) -> dict:
    conn = db.connect()
    try:
        return _events(conn, person_id, "real", date)
    finally:
        conn.close()


def _events(conn, person_id: str, surface: str, date: str | None = None) -> dict:
    _person_exists(conn, person_id)
    day = date or now()[:10]
    rows = conn.execute(
        "SELECT * FROM event WHERE person_id = ? AND substr(ts,1,10) = ? AND status <> 'void' "
        "ORDER BY alert DESC, ts",
        (person_id, day)).fetchall()
    _gc()
    drafts = [{k: v for k, v in d.items() if k not in ("_ts", "_surface")} | {"draft_id": did}
              for did, d in DRAFTS.items()
              if d["person_id"] == person_id and d["_surface"] == surface]
    return {"person_id": person_id, "date": day,
            "events": [_event_public(r) for r in rows], "drafts": drafts}


@router.get("/persons/{person_id}/handover")
def handover(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _handover(conn, person_id)
    finally:
        conn.close()


def _handover(conn, person_id: str) -> dict:
    _person_exists(conn, person_id)
    events = conn.execute(
        "SELECT * FROM event WHERE person_id = ? AND status = 'confirmed' ORDER BY ts DESC LIMIT 50",
        (person_id,)).fetchall()
    fu = conn.execute(
        "SELECT e.*, f.ts AS closed_at, f.closed_by, f.note AS close_note, "
        "c.claimed_by, c.claimed_at "
        "FROM event e LEFT JOIN followup_log f ON f.event_id = e.id "
        "LEFT JOIN handover_claim c ON c.event_id = e.id "
        "WHERE e.person_id = ? AND e.status = 'confirmed' AND e.followup IS NOT NULL "
        "AND trim(e.followup) <> '' ORDER BY e.ts", (person_id,)).fetchall()
    open_items, closed_items = [], []
    for r in fu:
        base = {"event_id": r["id"], "action": r["action"], "followup": r["followup"],
                "ts": r["ts"], "confirmed_by": r["confirmed_by"],
                "claimed_by": r["claimed_by"], "claimed_at": r["claimed_at"],
                "alert": r["alert"], "alert_words": json.loads(r["alert_words"] or "[]"),
                "followup_due": r["followup_due"], "followup_escalated": r["followup_escalated"]}
        if r["closed_at"]:
            closed_items.append({**base, "closed_at": r["closed_at"], "closed_by": r["closed_by"],
                                 "note": r["close_note"]})
        else:
            open_items.append(base)
    return {"person_id": person_id, "events": [_event_public(r) for r in events],
            "open_followups": open_items, "closed_followups": closed_items,
            "policy": "交接只给已确认的记录；办结与认领另留痕，不改原记录。"}


@router.post("/followups/{event_id}/close")
def close_followup(event_id: str, body: CloseReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _close(conn, event_id, body, account)
    finally:
        conn.close()


def _close(conn, event_id: str, body: CloseReq, account: dict) -> dict:
    row = conn.execute("SELECT * FROM event WHERE id = ?", (event_id,)).fetchone()
    if row is None:
        raise LookupError("事件不存在")
    if not (row["followup"] or "").strip():
        raise ValueError("这条记录没有挂待跟进，不需要办结")
    if row["status"] == "void":
        raise ValueError("这条记录已作废，不能再办结")
    done = conn.execute("SELECT * FROM followup_log WHERE event_id = ?", (event_id,)).fetchone()
    if done is not None:
        raise ValueError(f"这条待跟进已由 {done['closed_by']} 办结过，不重复记")
    fid = new_id("fl")
    conn.execute("INSERT INTO followup_log (id, event_id, ts, closed_by, note) VALUES (?,?,?,?,?)",
                 (fid, event_id, now(), account["username"], body.note))
    audit(conn, account["username"], account["role"], "followup_close", f"followup/{fid}",
          row["followup"], f"办结：{body.note or '无备注'}")
    conn.commit()
    return {"followup_id": fid, "event_id": event_id, "closed_by": account["username"],
            "closed_at": now(), "followup": row["followup"]}


@router.post("/handover/claim")
def claim(body: ClaimReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return _claim(conn, body, account)
    finally:
        conn.close()


def _claim(conn, body: ClaimReq, account: dict) -> dict:
    row = conn.execute("SELECT * FROM event WHERE id = ?", (body.event_id,)).fetchone()
    if row is None:
        raise LookupError("事件不存在")
    if row["status"] != "confirmed":
        raise ValueError("只能认领已确认的记录")
    done = conn.execute("SELECT * FROM handover_claim WHERE event_id = ?", (body.event_id,)).fetchone()
    if done is not None:
        raise ValueError(f"这条已由 {done['claimed_by']} 认领")
    cid = new_id("hc")
    conn.execute("INSERT INTO handover_claim (id, event_id, claimed_by, claimed_at) VALUES (?,?,?,?)",
                 (cid, body.event_id, account["username"], now()))
    audit(conn, account["username"], account["role"], "handover_claim", f"event/{body.event_id}",
          None, account["username"])
    conn.commit()
    return {"claim_id": cid, "event_id": body.event_id, "claimed_by": account["username"],
            "claimed_at": now()}
