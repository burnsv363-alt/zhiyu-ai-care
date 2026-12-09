"""S5 语音输入：仅本地 ASR。音频转发给回环引擎，不出院、不落盘、审计不记内容。
红线：识别文字只是草稿素材，必须人工核对采用后才进表单；语音不可用时打字照常。
S9：老人录音通道 elder-transcribe 须 voice 授权+伦理审查双闸（fail-closed），护理员通道不变。"""
import json
import os
import urllib.error
import urllib.request

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel

from core import db, voice_polish
from core.audit import audit
from core.auth import get_account, require_password_changed
from core.errors import ForbiddenError
from modules import compliance

router = APIRouter(prefix="/api/voice", tags=["voice"])

MAX_AUDIO = 4 * 1024 * 1024
NOTE = "录音只在本机识别，不出院、不落盘；识别文字须人工核对后才算数。"


def _base() -> str:
    return os.environ.get("VOICE_URL", "http://127.0.0.1:8010").rstrip("/")


def _engine(path: str, data: bytes | None = None, timeout: float = 30.0) -> dict:
    req = urllib.request.Request(
        _base() + path, data=data, method="POST" if data is not None else "GET",
        headers={"Content-Type": "audio/wav"} if data is not None else {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read(1 << 20))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read(1 << 20))
        except Exception:  # noqa: BLE001
            raise ValueError("语音引擎返回异常") from None


@router.get("/status")
def status(account: dict = Depends(require_password_changed)) -> dict:
    try:
        h = _engine("/health", timeout=1.5)
        return {"available": bool(h.get("ok")), "engine": h.get("engine"),
                "model": h.get("model"), "vad": h.get("vad"), "device": h.get("device"),
                "llm_polish": voice_polish.available(),
                "fallback_note": h.get("fallback_note") or "", "note": NOTE}
    except Exception:  # noqa: BLE001
        return {"available": False, "reason": "语音服务未启动或不可用，可继续打字记录", "note": NOTE}


@router.get("/elder-gate")
def elder_gate(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        return {"person_id": person_id, **compliance.voice_gate(conn, person_id)}
    finally:
        conn.close()


def _attach_polish(result: dict) -> dict:
    """低置信度时自动附带大模型方言谐音顺句建议，绝不覆盖原始转写 text。"""
    result["llm_available"] = voice_polish.available()
    if voice_polish.should_auto_polish(result):
        p = voice_polish.polish(result.get("text") or "", hotwords=result.get("hotwords"))
        if p and p.get("changed"):
            result["llm_suggestion"] = p["suggested"]
            result["llm_reason"] = p.get("reason") or ""
            result["llm_model"] = p.get("model") or ""
            result["llm_latency_ms"] = p.get("latency_ms")
    return result


class PolishIn(BaseModel):
    text: str
    hotwords: list[str] | None = None


@router.post("/polish")
def polish_text(body: PolishIn, account: dict = Depends(require_password_changed)) -> dict:
    """手动触发大模型方言谐音顺句（只传短文本，不传音频、不落审计明文）。"""
    text = (body.text or "").strip()
    if len(text) < 2:
        raise ValueError("待校对文字太短")
    if len(text) > 400:
        raise ValueError("单次最多校对 400 字")
    avail = voice_polish.available()
    if not avail:
        return {"ok": False, "available": False, "error": "大模型兜底未启用，请手动核对文字"}
    p = voice_polish.polish(text, hotwords=body.hotwords, timeout=6.0)
    conn = db.connect()
    try:
        audit(conn, account["username"], account["role"], "voice_llm_polish", "voice", None,
              f"ok={p is not None} changed={bool(p and p.get('changed'))} latency_ms={p.get('latency_ms') if p else 0}")
        conn.commit()
    finally:
        conn.close()
    if p is None:
        return {"ok": False, "available": True, "error": "大模型暂时忙或结果未通过高危词校验，请手动修改"}
    return {"ok": True, "available": True, **p}


@router.post("/elder-transcribe")
async def elder_transcribe(person_id: str = Form(...), audio: UploadFile = File(...),
                           account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        gate = compliance.voice_gate(conn, person_id)
        if not gate["allowed"]:
            audit(conn, account["username"], account["role"], "elder_voice_refused",
                  f"person/{person_id}", None, "；".join(gate["reasons"]))
            conn.commit()
            raise ForbiddenError("老人录音未放行：" + "；".join(gate["reasons"]))
    finally:
        conn.close()
    data = await audio.read(MAX_AUDIO + 1)
    if not data:
        raise ValueError("没有收到录音")
    if len(data) > MAX_AUDIO:
        raise ValueError("录音太大（最长 90 秒），请分段说")
    try:
        result = _engine("/transcribe", data=data, timeout=60.0)
    except ValueError:
        raise
    except Exception:  # noqa: BLE001
        result = {"ok": False, "error": "语音服务不可用，请稍后再试或改用打字"}
    if result.get("ok"):
        result = _attach_polish(result)
    conn = db.connect()
    try:
        audit(conn, account["username"], account["role"], "elder_voice_transcribe",
              f"person/{person_id}", None,
              f"ok={bool(result.get('ok'))} latency_ms={result.get('latency_ms')} llm={bool(result.get('llm_suggestion'))}")
        conn.commit()
    finally:
        conn.close()
    return result


@router.post("/transcribe")
async def transcribe(audio: UploadFile = File(...), account: dict = Depends(require_password_changed)) -> dict:
    data = await audio.read(MAX_AUDIO + 1)
    if not data:
        raise ValueError("没有收到录音")
    if len(data) > MAX_AUDIO:
        raise ValueError("录音太大（最长 90 秒），请分段说")
    try:
        result = _engine("/transcribe", data=data, timeout=60.0)
    except ValueError:
        raise
    except Exception:  # noqa: BLE001
        result = {"ok": False, "error": "语音服务不可用，请稍后再试或改用打字"}
    if result.get("ok"):
        result = _attach_polish(result)
    conn = db.connect()
    try:
        audit(conn, account["username"], account["role"], "voice_transcribe", "voice", None,
              f"ok={bool(result.get('ok'))} latency_ms={result.get('latency_ms')} llm={bool(result.get('llm_suggestion'))}")
        conn.commit()
    finally:
        conn.close()
    return result
