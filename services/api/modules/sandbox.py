"""S6 练习沙箱路由：与主闭环同逻辑、物理隔离的练习面。
fail-closed 守卫在 core/sandbox；只接受 prac- 虚构编号；模型层硬关（虚构资料不出院）；
练习留痕只记过程，无评分、无排名。"""
from fastapi import APIRouter, Depends

from core import sandbox, sandbox_seed
from core.auth import get_account, require_password_changed
from modules import assist, events, intent, knowledge, takeover

router = APIRouter(prefix="/api/sandbox", tags=["sandbox"])


def _conn():
    return sandbox.connect()


@router.get("/persons")
def list_persons(account: dict = Depends(require_password_changed)) -> dict:
    conn = _conn()
    try:
        rows = conn.execute("SELECT * FROM person ORDER BY bed_no, id").fetchall()
        from modules.persons import _public
        return {"persons": [_public(r) for r in rows], "notice": sandbox.NOTICE}
    finally:
        conn.close()


@router.get("/persons/{person_id}/takeover")
def sb_takeover(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(person_id)
    conn = _conn()
    try:
        return takeover.takeover_view(conn, person_id)
    finally:
        conn.close()


@router.get("/persons/{person_id}/tips")
def sb_tips(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(person_id)
    conn = _conn()
    try:
        rows = conn.execute("SELECT * FROM tip WHERE person_id = ? ORDER BY updated_at DESC, id",
                            (person_id,)).fetchall()
        items = [knowledge._public(r, knowledge._latest_review(conn, r["id"]) if r["status"] == "confirmed" else None)
                 for r in rows]
        return {"person_id": person_id, "items": items,
                "note": "虚构剧本里的已核实做法，供练习核对流程。"}
    finally:
        conn.close()


@router.post("/assist/match")
def sb_match(body: assist.MatchReq, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(body.person_id)
    conn = _conn()
    try:
        return assist._match(conn, body)
    finally:
        conn.close()


@router.post("/assist/sessions")
def sb_session(body: assist.SessionReq, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(body.person_id)
    body.use_model = False  # 虚构资料不进模型层，请求了也硬关
    conn = _conn()
    try:
        sandbox.ensure_practitioner(conn, account)
        return assist._run_session(body, account, conn=conn)
    finally:
        conn.close()


@router.post("/assist/feedback")
def sb_feedback(body: assist.FeedbackReq, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(body.person_id)
    conn = _conn()
    try:
        return assist._feedback(conn, body, account)
    finally:
        conn.close()


@router.get("/assist/persons/{person_id}/feedbacks")
def sb_feedbacks(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(person_id)
    conn = _conn()
    try:
        return assist._feedbacks(conn, person_id)
    finally:
        conn.close()


@router.post("/events/draft")
def sb_draft(body: events.DraftReq, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(body.person_id)
    conn = _conn()
    try:
        return events._draft(conn, body, account, "sandbox")
    finally:
        conn.close()


@router.post("/events/confirm")
def sb_confirm(body: events.ConfirmReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = _conn()
    try:
        return events._confirm(conn, body, account, "sandbox")
    finally:
        conn.close()


@router.post("/events/{event_id}/revise")
def sb_revise(event_id: str, body: events.ReviseReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = _conn()
    try:
        return events._revise(conn, event_id, body, account)
    finally:
        conn.close()


@router.get("/persons/{person_id}/events")
def sb_events(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(person_id)
    conn = _conn()
    try:
        return events._events(conn, person_id, "sandbox")
    finally:
        conn.close()


@router.get("/persons/{person_id}/handover")
def sb_handover(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(person_id)
    conn = _conn()
    try:
        return events._handover(conn, person_id)
    finally:
        conn.close()


@router.post("/followups/{event_id}/close")
def sb_close(event_id: str, body: events.CloseReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = _conn()
    try:
        return events._close(conn, event_id, body, account)
    finally:
        conn.close()


@router.post("/handover/claim")
def sb_claim(body: events.ClaimReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = _conn()
    try:
        return events._claim(conn, body, account)
    finally:
        conn.close()


@router.get("/intent/categories")
def sb_intent_categories(account: dict = Depends(require_password_changed)) -> dict:
    conn = _conn()
    try:
        return {"categories": intent._categories(conn)}
    finally:
        conn.close()


@router.get("/intent/persons/{person_id}/cases")
def sb_intent_cases(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(person_id)
    conn = _conn()
    try:
        return intent._cases(conn, person_id)
    finally:
        conn.close()


@router.post("/intent/match")
def sb_intent_match(body: intent.MatchReq, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(body.person_id)
    conn = _conn()
    try:
        return intent._match(conn, body)
    finally:
        conn.close()


@router.post("/intent/sessions")
def sb_intent_session(body: intent.SessionReq, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(body.person_id)
    conn = _conn()
    try:
        sandbox.ensure_practitioner(conn, account)
        return intent._session(conn, body, account)
    finally:
        conn.close()


@router.post("/intent/feedback")
def sb_intent_feedback(body: intent.FeedbackReq, account: dict = Depends(require_password_changed)) -> dict:
    sandbox.reject_person_id(body.person_id)
    conn = _conn()
    try:
        sandbox.ensure_practitioner(conn, account)
        return intent._feedback(conn, body, account)
    finally:
        conn.close()


@router.post("/intent/cases/{case_id}/confirm")
def sb_intent_confirm(case_id: str, body: intent.CaseConfirmReq, account: dict = Depends(require_password_changed)) -> dict:
    conn = _conn()
    try:
        return intent._confirm_case(conn, case_id, body, account)
    finally:
        conn.close()


@router.get("/practice-log")
def practice_log(account: dict = Depends(require_password_changed)) -> dict:
    conn = _conn()
    try:
        sessions = conn.execute(
            "SELECT * FROM assist_session WHERE account_id = ? ORDER BY created_at DESC, id LIMIT 50",
            (account["id"],)).fetchall()
        items = []
        for s in sessions:
            fbs = conn.execute("SELECT label, observed_text, confirmed_at FROM feedback "
                               "WHERE session_id = ? ORDER BY confirmed_at", (s["id"],)).fetchall()
            person = conn.execute("SELECT name FROM person WHERE id = ?", (s["person_id"],)).fetchone()
            items.append({"session_id": s["id"], "person_id": s["person_id"],
                          "person_name": person["name"] if person else s["person_id"],
                          "observation": s["observation"], "state": s["state"],
                          "created_at": s["created_at"],
                          "feedbacks": [dict(f) for f in fbs]})
        return {"items": items,
                "note": "这里只留你练过的过程，供自己回看；不打分、不排名、不进任何考核。"}
    finally:
        conn.close()
