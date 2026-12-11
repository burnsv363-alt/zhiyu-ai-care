"""S5 语音输入与亲情音色陪伴：仅本地 ASR / 本地 Audio8-TTS。
音频转发给回环引擎，不出院、审计不记内容；亲情音色样本须家属明确授权，可随时撤回并物理销毁。
红线：识别文字只是草稿素材，必须人工核对采用后才进表单；语音不可用时打字与浏览器播报照常。
S9：老人录音通道 elder-transcribe 须 voice 授权+伦理审查双闸（fail-closed），护理员通道不变。"""
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from core import db, safety, voice_polish
from core.audit import audit, now
from core.auth import require_admin, require_password_changed
from core.config import db_path
from core.errors import ForbiddenError
from modules import compliance

router = APIRouter(prefix="/api/voice", tags=["voice"])

MAX_AUDIO = 4 * 1024 * 1024
MIN_FAMILY_VOICE_SEC = 0.5
MAX_FAMILY_VOICE_SEC = 20.0
NOTE = "录音与亲情音色均只在本机处理，不出院；识别文字须人工核对后才算数。"


def _base() -> str:
    return os.environ.get("VOICE_URL", "http://127.0.0.1:8010").rstrip("/")


def _family_voice_dir() -> Path:
    base = db_path()
    if str(base) == ":memory:":
        return Path.cwd() / "data" / "family_voices"
    return base.parent / "family_voices"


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


def _engine_json(path: str, payload: dict, timeout: float = 45.0) -> tuple[int, str, bytes]:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        _base() + path, data=raw, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            ctype = r.headers.get("Content-Type", "application/octet-stream")
            return r.status, ctype, r.read(16 * 1024 * 1024)
    except urllib.error.HTTPError as e:
        ctype = e.headers.get("Content-Type", "application/json")
        return e.code, ctype, e.read(1 << 20)


def _validate_wav(data: bytes) -> float:
    try:
        with wave.open(io.BytesIO(data), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.getnframes()
            if rate <= 0:
                raise ValueError("WAV 采样率无效")
            dur = frames / float(rate)
    except wave.Error:
        raise ValueError("请上传标准 WAV 格式音频（推荐 5–15 秒清晰人声）") from None
    if dur < MIN_FAMILY_VOICE_SEC or dur > MAX_FAMILY_VOICE_SEC:
        raise ValueError("参考音频时长需在 1–20 秒之间（推荐 5–10 秒清晰朗读）")
    return round(dur, 2)


def _row_to_family_voice(row) -> dict:
    ref_path = Path(row["ref_audio_path"]) if row["ref_audio_path"] else None
    return {
        "id": row["id"],
        "person_id": row["person_id"],
        "relation_label": row["relation_label"],
        "speaker_name": row["speaker_name"],
        "ref_text": row["ref_text"],
        "consent_status": row["consent_status"],
        "consented_by": row["consented_by"],
        "consented_at": row["consented_at"],
        "note": row["note"],
        "has_audio": bool(ref_path and ref_path.is_file()),
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@router.get("/status")
def status(account: dict = Depends(require_password_changed)) -> dict:
    try:
        h = _engine("/health", timeout=1.5)
        return {
            "available": bool(h.get("ok")),
            "engine": h.get("engine"),
            "model": h.get("model"),
            "vad": h.get("vad"),
            "device": h.get("device"),
            "llm_polish": voice_polish.available(),
            "tts_available": bool(h.get("tts_available", False)),
            "tts_engine": h.get("tts_engine") or "off",
            "tts_model": h.get("tts_model") or "",
            "tts_reason": h.get("tts_reason") or "",
            "fallback_note": h.get("fallback_note") or "",
            "note": NOTE,
        }
    except Exception:  # noqa: BLE001
        return {
            "available": False,
            "tts_available": False,
            "tts_engine": "off",
            "reason": "语音服务未启动或不可用，可继续打字记录",
            "note": NOTE,
        }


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


# ────────────────────────── 亲情音色陪伴（Audio8-TTS-Realistic-Air 0.6B）──────────────────────────

@router.get("/family/{person_id}")
def list_family_voices(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        rows = conn.execute(
            "SELECT * FROM family_voice WHERE person_id = ? "
            "ORDER BY CASE consent_status WHEN 'given' THEN 0 ELSE 1 END, updated_at DESC",
            (person_id,),
        ).fetchall()
        return {"person_id": person_id, "voices": [_row_to_family_voice(r) for r in rows]}
    finally:
        conn.close()


@router.post("/family/{person_id}")
async def register_family_voice(
    person_id: str,
    relation_label: str = Form(...),
    speaker_name: str = Form(""),
    ref_text: str = Form(...),
    consented_by: str = Form(...),
    consent_confirmed: bool = Form(False),
    note: str = Form(""),
    audio: UploadFile = File(...),
    account: dict = Depends(require_admin),
) -> dict:
    rel = relation_label.strip()[:24]
    spk = speaker_name.strip()[:32]
    rtxt = ref_text.strip()[:200]
    cby = consented_by.strip()[:32]
    nt = note.strip()[:120]
    if not consent_confirmed:
        raise ValueError("必须确认已获得家属本人明确授权，方可登记亲情音色")
    if not rel:
        raise ValueError("请填写家属称呼关系（如：女儿、儿子、孙子）")
    if len(rtxt) < 4:
        raise ValueError("请准确填写参考音频里说的话（至少 4 个字，用于零样本克隆对齐）")
    if not cby:
        raise ValueError("请填写授权人姓名")

    data = await audio.read(MAX_AUDIO + 1)
    if not data:
        raise ValueError("请上传家属参考音频（WAV）")
    if len(data) > MAX_AUDIO:
        raise ValueError("参考音频文件不能超过 4 MB")
    dur = _validate_wav(data)

    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        voice_id = "fv_" + uuid.uuid4().hex[:12]
        base_dir = _family_voice_dir().resolve()
        out_dir = (base_dir / person_id).resolve()
        if not out_dir.is_relative_to(base_dir):
            raise ValueError("非法的档案标识")
        out_dir.mkdir(parents=True, exist_ok=True)
        wav_path = out_dir / f"{voice_id}.wav"
        wav_path.write_bytes(data)

        ts = now()
        conn.execute(
            "INSERT INTO family_voice "
            "(id, person_id, relation_label, speaker_name, ref_audio_path, ref_text, "
            " consent_status, consented_by, consented_at, note, created_by, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (voice_id, person_id, rel, spk, str(wav_path), rtxt, "given", cby, ts, nt, account["username"], ts, ts),
        )
        audit(
            conn,
            account["username"],
            account["role"],
            "family_voice_register",
            f"person/{person_id}",
            None,
            f"voice_id={voice_id} relation={rel} dur={dur}s consented_by={cby}",
        )
        conn.commit()
        row = conn.execute("SELECT * FROM family_voice WHERE id = ?", (voice_id,)).fetchone()
        return {"ok": True, "voice": _row_to_family_voice(row)}
    finally:
        conn.close()


@router.post("/family/{person_id}/{voice_id}/withdraw")
def withdraw_family_voice(
    person_id: str,
    voice_id: str,
    account: dict = Depends(require_admin),
) -> dict:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM family_voice WHERE id = ? AND person_id = ?",
            (voice_id, person_id),
        ).fetchone()
        if row is None:
            raise LookupError("亲情音色记录不存在")
        ref_path = Path(row["ref_audio_path"]) if row["ref_audio_path"] else None
        base_dir = _family_voice_dir().resolve()
        if ref_path and ref_path.is_file() and ref_path.resolve().is_relative_to(base_dir):
            try:
                ref_path.unlink(missing_ok=True)
            except OSError:
                pass
        ts = now()
        conn.execute(
            "UPDATE family_voice SET consent_status = 'withdrawn', ref_audio_path = '', updated_at = ? "
            "WHERE id = ? AND person_id = ?",
            (ts, voice_id, person_id),
        )
        audit(
            conn,
            account["username"],
            account["role"],
            "family_voice_withdraw",
            f"person/{person_id}",
            f"voice_id={voice_id} relation={row['relation_label']} status={row['consent_status']}",
            "status=withdrawn audio_purged=True",
        )
        conn.commit()
    finally:
        conn.close()

    # 尽力通知本地语音引擎清空对应缓存（引擎离线不阻塞撤回）
    try:
        _engine_json("/tts-cache/clear", {"prefix": voice_id}, timeout=2.0)
    except Exception:  # noqa: BLE001
        pass

    return {"ok": True, "voice_id": voice_id, "consent_status": "withdrawn"}


class FamilySpeakIn(BaseModel):
    person_id: str
    text: str
    voice_id: str | None = None


@router.post("/speak")
def speak_family_voice(body: FamilySpeakIn, account: dict = Depends(require_password_changed)):
    text = (body.text or "").strip()
    if len(text) < 2:
        raise ValueError("播报文字太短")
    if len(text) > 260:
        raise ValueError("单次亲情播报最长 260 字")
    if safety.tip_unsafe(text) or any(w in text for w in ("接你回家", "接您回家", "来接你", "来接您", "明天来看", "马上就到")):
        raise ValueError("播报内容包含高危词、医疗指令或虚假承诺，已拦截以保护老人")

    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM person WHERE id = ?", (body.person_id,)).fetchone() is None:
            raise LookupError("档案不存在")
        if body.voice_id:
            row = conn.execute(
                "SELECT * FROM family_voice WHERE id = ? AND person_id = ? AND consent_status = 'given'",
                (body.voice_id, body.person_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM family_voice WHERE person_id = ? AND consent_status = 'given' "
                "ORDER BY updated_at DESC LIMIT 1",
                (body.person_id,),
            ).fetchone()
        if row is None:
            raise ForbiddenError("该老人尚未登记有效亲情音色授权，已回退系统播报")
        voice_id = row["id"]
        relation_label = row["relation_label"]
        ref_audio_path = row["ref_audio_path"]
        ref_text = row["ref_text"]
    finally:
        conn.close()

    if not ref_audio_path or not Path(ref_audio_path).is_file():
        return JSONResponse(
            status_code=503,
            content={"ok": False, "fallback": "browser_tts", "error": "参考音频文件缺失，请重新上传或改用系统播报"},
        )

    try:
        code, ctype, raw = _engine_json(
            "/speak",
            {
                "text": text,
                "ref_audio_path": ref_audio_path,
                "ref_text": ref_text,
                "cache_prefix": voice_id,
            },
            timeout=45.0,
        )
    except Exception:  # noqa: BLE001
        return JSONResponse(
            status_code=503,
            content={"ok": False, "fallback": "browser_tts", "error": "本地亲情音色引擎未启动，已回退系统播报"},
        )

    ok_wav = code == 200 and "audio/wav" in ctype.lower()
    conn = db.connect()
    try:
        audit(
            conn,
            account["username"],
            account["role"],
            "family_voice_speak",
            f"person/{body.person_id}",
            None,
            f"ok={ok_wav} voice_id={voice_id} relation={relation_label} chars={len(text)}",
        )
        conn.commit()
    finally:
        conn.close()

    if ok_wav:
        return Response(
            content=raw,
            media_type="audio/wav",
            headers={"X-Family-Voice-Label": urllib.parse.quote(relation_label)},
        )

    err_msg = "本地亲情音色合成暂不可用，已回退系统播报"
    try:
        parsed = json.loads(raw.decode("utf-8"))
        if isinstance(parsed, dict) and parsed.get("error"):
            err_msg = str(parsed["error"])
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(
        status_code=503 if code >= 500 else code,
        content={"ok": False, "fallback": "browser_tts", "error": err_msg},
    )
