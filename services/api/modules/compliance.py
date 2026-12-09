"""S4 合规：按人授权硬闸、告知版本、模型全局开关、调用审计。
红线：未授权/已撤回者的文本绝不进云端；授权与开关变化使缓存建议失效。
S9 扩展：授权分类型 text/voice/case；老人录音须 voice 授权+机构伦理审查 approved 双闸；
监护人代签须登记姓名/关系/签署时间；案例出院须 case 授权且只出表达式+类别。"""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from core import db, llm
from core.audit import audit, new_id, now
from core.auth import get_account, require_admin, require_password_changed
from core.errors import ForbiddenError
from modules import qa

router = APIRouter(prefix="/api", tags=["compliance"])

RECIPIENT = "https://api.deepseek.com（DeepSeek 官方接口）"
CONSENT_KINDS = ("text", "voice", "case")


class ConsentReq(BaseModel):
    status: str = Field(pattern=r"^(given|withdrawn)$")
    kind: str = Field(default="text", pattern=r"^(text|voice|case)$")
    notice_version_id: str | None = None
    note: str | None = Field(default=None, max_length=500)
    proxy_signed: bool = False
    guardian_name: str | None = Field(default=None, max_length=64)
    guardian_relation: str | None = Field(default=None, max_length=32)
    guardian_signed_at: str | None = Field(default=None, max_length=40)
    ethics_review_id: str | None = None


class EthicsReq(BaseModel):
    scope: str = Field(min_length=1, max_length=200)
    organization: str = Field(min_length=1, max_length=120)
    conclusion: str = Field(pattern=r"^(approved|rejected|pending)$")
    doc_no: str | None = Field(default=None, max_length=64)
    reviewed_at: str | None = Field(default=None, max_length=40)
    simulated: bool = False
    note: str | None = Field(default=None, max_length=500)


class NoticeReq(BaseModel):
    version: str = Field(min_length=1, max_length=32)
    text: str = Field(min_length=1, max_length=4000)


class SwitchReq(BaseModel):
    enabled: bool


def current_consent(conn, person_id: str, kind: str = "text"):
    return conn.execute(
        "SELECT * FROM consent WHERE person_id = ? AND kind = ? "
        "ORDER BY recorded_at DESC, rowid DESC LIMIT 1",
        (person_id, kind)).fetchone()


def consent_given(conn, person_id: str, kind: str = "text") -> bool:
    row = current_consent(conn, person_id, kind)
    return row is not None and row["status"] == "given"


def latest_ethics(conn, conclusion: str = "approved"):
    return conn.execute(
        "SELECT * FROM ethics_review WHERE conclusion = ? "
        "ORDER BY recorded_at DESC, rowid DESC LIMIT 1", (conclusion,)).fetchone()


def voice_gate(conn, person_id: str) -> dict:
    """老人录音双闸：voice 授权 given + 机构伦理审查 approved。fail-closed，逐条给原因。"""
    reasons = []
    row = current_consent(conn, person_id, "voice")
    if row is None:
        reasons.append("未登记语音授权（须管理员登记，可监护人代签）")
    elif row["status"] != "given":
        reasons.append("语音授权已撤回")
    if latest_ethics(conn) is None:
        reasons.append("无已通过的伦理/专业审查记录")
    return {"allowed": not reasons, "reasons": reasons}


def switch_enabled(conn) -> bool:
    row = conn.execute("SELECT enabled FROM model_switch WHERE id = 1").fetchone()
    return bool(row and row["enabled"])


def effective_status(conn) -> tuple[str, dict | None]:
    status, cfg = llm.settings()
    if status == "ready" and not switch_enabled(conn):
        return "switch_off", cfg
    return status, cfg


@router.get("/assist/model-status")
def model_status(account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        status, _cfg = effective_status(conn)
        base = llm.public_status()
        base["status"] = status
        base["available"] = status == "ready"
        base["consent_required"] = True
        base["consent_note"] = "每位老人须由管理员登记「已授权」后，其文本才可进入云端模型；未授权者只走确定性流程。"
        base["simulated_allowed"] = qa.simulated_input_allowed()
        return base
    finally:
        conn.close()


@router.get("/persons/{person_id}/consent")
def get_consent(person_id: str, kind: str = Query(default="text", pattern=r"^(text|voice|case)$"),
                account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        rows = conn.execute(
            "SELECT c.*, n.version AS notice_version FROM consent c "
            "LEFT JOIN notice_version n ON n.id = c.notice_version_id "
            "WHERE c.person_id = ? AND c.kind = ? ORDER BY c.recorded_at DESC, c.rowid DESC",
            (person_id, kind)).fetchall()
        cur = rows[0] if rows else None
        kinds = {}
        for k in CONSENT_KINDS:
            r = current_consent(conn, person_id, k)
            kinds[k] = r["status"] if r else "not_given"
        return {"person_id": person_id, "kind": kind,
                "current": dict(cur) if cur else {"status": "not_given"},
                "history": [dict(r) for r in rows],
                "kinds": kinds, "voice_gate": voice_gate(conn, person_id)}
    finally:
        conn.close()


@router.get("/admin/consent-overview")
def consent_overview(admin: dict = Depends(require_admin)) -> dict:
    """授权总览：每位老人 × 三类型当前态。未授权者服务端硬闸禁止调用大模型，此表仅可视化。"""
    conn = db.connect()
    try:
        persons = conn.execute(
            "SELECT id, name, preferred_name, bed_no FROM person WHERE status = 'active' "
            "ORDER BY bed_no, name").fetchall()
        out = []
        for p in persons:
            kinds, notice_version, proxy = {}, None, 0
            for k in CONSENT_KINDS:
                r = current_consent(conn, p["id"], k)
                kinds[k] = r["status"] if r else "not_given"
                if k == "text" and r is not None:
                    n = conn.execute("SELECT version FROM notice_version WHERE id = ?",
                                     (r["notice_version_id"],)).fetchone()
                    notice_version = n["version"] if n else None
                if k == "voice" and r is not None:
                    proxy = r["proxy_signed"]
            out.append({"person_id": p["id"], "name": p["name"],
                        "preferred_name": p["preferred_name"], "bed_no": p["bed_no"],
                        "kinds": kinds, "notice_version": notice_version, "proxy_signed": proxy,
                        "voice_allowed": voice_gate(conn, p["id"])["allowed"]})
        return {"overview": out,
                "note": "未授权/已撤回的老人禁止调用大模型与老人录音；登记在下方案例区逐人办理。"}
    finally:
        conn.close()


@router.post("/persons/{person_id}/consent")
def set_consent(person_id: str, body: ConsentReq, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        notice_id = None
        ethics_id = None
        if body.status == "given":
            if not body.notice_version_id:
                raise ValueError("登记授权必须绑定一个告知版本")
            n = conn.execute("SELECT id FROM notice_version WHERE id = ?", (body.notice_version_id,)).fetchone()
            if n is None:
                raise ValueError("告知版本不存在")
            notice_id = n["id"]
            if body.kind == "voice":
                if not body.ethics_review_id:
                    raise ValueError("语音授权必须绑定伦理/专业审查记录")
                e = conn.execute("SELECT * FROM ethics_review WHERE id = ?",
                                 (body.ethics_review_id,)).fetchone()
                if e is None:
                    raise ValueError("伦理审查记录不存在")
                if e["conclusion"] != "approved":
                    raise ValueError("伦理审查未通过，不能登记语音授权")
                ethics_id = e["id"]
            if body.proxy_signed:
                if not (body.guardian_name and body.guardian_relation and body.guardian_signed_at):
                    raise ValueError("监护人代签须登记姓名、关系与签署时间")
        cid = new_id("cs")
        conn.execute(
            "INSERT INTO consent (id, person_id, status, notice_version_id, note, recorded_by, recorded_at, "
            "kind, proxy_signed, guardian_name, guardian_relation, guardian_signed_at, ethics_review_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, person_id, body.status, notice_id, body.note, admin["username"], now(),
             body.kind, 1 if body.proxy_signed else 0,
             body.guardian_name if body.proxy_signed else None,
             body.guardian_relation if body.proxy_signed else None,
             body.guardian_signed_at if body.proxy_signed else None, ethics_id))
        audit(conn, admin["username"], "admin", "consent_" + body.status, f"person/{person_id}",
              None, f"{body.kind}/{body.status}"
              + ("（监护人代签）" if body.proxy_signed else "")
              + (f"（告知 {notice_id}）" if notice_id else "")
              + (f"（伦理 {ethics_id}）" if ethics_id else ""))
        conn.commit()
        return {"consent_id": cid, "status": body.status, "kind": body.kind}
    finally:
        conn.close()


@router.get("/admin/ethics-reviews")
def list_ethics(admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM ethics_review ORDER BY recorded_at DESC, rowid DESC").fetchall()
        return {"reviews": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.post("/admin/ethics-reviews")
def create_ethics(body: EthicsReq, admin: dict = Depends(require_admin)) -> dict:
    if body.simulated and not qa.simulated_input_allowed():
        raise ValueError("正式库拒收虚构演示审查记录：演示请用沙箱或临时库（ALLOW_SIMULATED_INPUT）")
    if body.conclusion == "approved" and not (body.doc_no and body.reviewed_at):
        raise ValueError("通过的审查必须登记文号与审查日期")
    conn = db.connect()
    try:
        eid = new_id("er")
        conn.execute(
            "INSERT INTO ethics_review (id, scope, organization, conclusion, doc_no, reviewed_at, "
            "simulated, note, recorded_by, recorded_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (eid, body.scope, body.organization, body.conclusion, body.doc_no, body.reviewed_at,
             1 if body.simulated else 0, body.note, admin["username"], now()))
        audit(conn, admin["username"], "admin", "ethics_review_register", f"ethics/{eid}", None,
              f"{body.conclusion}（{body.organization}）" + ("［虚构演示］" if body.simulated else ""))
        conn.commit()
        return {"review_id": eid, "conclusion": body.conclusion, "simulated": body.simulated}
    finally:
        conn.close()


@router.get("/persons/{person_id}/cases/export")
def export_cases(person_id: str, admin: dict = Depends(require_admin)) -> dict:
    """案例出院闸：case 授权 given 才放行；只出表达式+类别，不含任何身份信息。"""
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        if not consent_given(conn, person_id, "case"):
            raise ForbiddenError("未登记案例出院授权，案例不出院")
        rows = conn.execute(
            "SELECT c.expression, k.label AS category_label FROM elder_case c "
            "JOIN intent_category k ON k.id = c.intent_category "
            "WHERE c.person_id = ? AND c.status = 'confirmed' "
            "ORDER BY c.weight_real DESC, c.updated_at DESC", (person_id,)).fetchall()
        items = [{"expression": r["expression"], "category": r["category_label"]} for r in rows]
        audit(conn, admin["username"], "admin", "case_export", f"person/{person_id}", None,
              f"confirmed×{len(items)}（仅表达式+类别）")
        conn.commit()
        return {"items": items,
                "note": "出院内容仅表达式+类别，不含姓名/编号/床位等身份信息"}
    finally:
        conn.close()


@router.get("/notices")
def list_notices(account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM notice_version ORDER BY created_at DESC").fetchall()
        return {"notices": [dict(r) for r in rows], "recipient": RECIPIENT}
    finally:
        conn.close()


@router.post("/notices")
def create_notice(body: NoticeReq, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM notice_version WHERE version = ?", (body.version,)).fetchone():
            raise ValueError("告知版本号已存在")
        nid = new_id("nv")
        conn.execute(
            "INSERT INTO notice_version (id, version, text, recipient, created_by, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (nid, body.version, body.text, RECIPIENT, admin["username"], now()))
        audit(conn, admin["username"], "admin", "notice_create", f"notice/{nid}", None, body.version)
        conn.commit()
        return {"notice_id": nid, "version": body.version}
    finally:
        conn.close()


@router.post("/admin/model-switch")
def set_switch(body: SwitchReq, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        conn.execute("UPDATE model_switch SET enabled = ?, updated_by = ?, updated_at = ? WHERE id = 1",
                     (1 if body.enabled else 0, admin["username"], now()))
        audit(conn, admin["username"], "admin", "model_switch", "model_switch/1", None,
              "enabled" if body.enabled else "disabled")
        conn.commit()
        return {"enabled": body.enabled}
    finally:
        conn.close()


@router.get("/admin/model-calls")
def model_calls(admin: dict = Depends(require_admin), limit: int = Query(default=100, ge=1, le=500)) -> dict:
    conn = db.connect()
    try:
        rows = conn.execute("SELECT * FROM model_call_audit ORDER BY created_at DESC, rowid DESC LIMIT ?",
                            (limit,)).fetchall()
        return {"calls": [dict(r) for r in rows]}
    finally:
        conn.close()