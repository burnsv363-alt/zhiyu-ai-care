"""对话模型层（护理员端"说一句 → 给做法"）：与受限契约层 core/llm.py 分开。

为什么不复用 llm.py：那一层只允许"摘录原文 + 选预设问题 + 选已核实模板"，没有任何自由措辞，
适合"建议必须可追溯到已核实条目"的旧链路；护理员端要的是"听懂了就给怎么做"，必须允许组织语言。

事实边界怎么兜：模型只收到服务端给的材料（档案摘要 / 个人记忆 / 最近记录 / 命中的知识条目 / 相似案例），
prompt 明确禁止诊断、剂量、预后、承诺；输出走 JSON 白名单字段，长度与条数硬校验；
任何失败返回 None，由上层降级（不是抛异常给护理员看）。
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import urllib.request
from urllib.parse import urlsplit

MAX_SECONDS = float(os.environ.get("CHAT_MODEL_TIMEOUT", "18"))
MAX_BYTES = 65536
_SLOTS = threading.BoundedSemaphore(4)

SYSTEM = """你是养老机构的护理助手，站在护理员身边帮他想"现在该怎么做"。
你只依据下面给的材料说话：老人档案、个人记忆、最近记录、已核实的知识条目、相似案例。

硬约束（违反即视为无效输出）：
1. 不做诊断、不给药物剂量、不预测病程、不替家属或医生承诺任何事。
2. 材料里没有的事实不许编；不确定就在 reply 里直说"这条我不太确定"。
3. 做法必须是护理员今天在机构里能立刻做的具体动作，不写"加强观察""注意安全"这类空话。
4. 语气像同事在旁边说话，不用"建议您"这种客服腔，不用敬语堆砌。
5. 老人说的话可能是方言、含糊、说不清，按最可能的意思理解，并在 question 里确认。

只输出一个 JSON 对象，字段固定：
{"reply": "一句回应，30-60字，先接住情绪再给方向",
 "actions": ["具体动作，每条不超过30字，最多3条"],
 "question": "要跟老人或家属确认的一句话，不超过25字；没有就给空字符串",
 "risk": "L1 或 L2",
 "basis": [{"type":"profile|memory|record|kb|case","text":"你依据的那条材料要点，不超过20字"}]}

risk 判定：出现跌倒、胸痛、喘不上气、意识改变、出血、说想死 → L1；其余 → L2。
L1 时 reply 第一句必须是"先别动/先扶稳/先叫人"这类即时动作，actions 给现场处置三步。
basis 最多3条，只能来自给的材料，不许写材料里没有的东西。"""


def settings() -> tuple[str, dict | None]:
    if os.environ.get("ASSIST_LLM_ENABLED", "0") != "1":
        return "disabled", None
    if os.environ.get("ASSIST_LLM_DEPLOYMENT_APPROVED", "0") != "1":
        return "approval_required", None
    base = os.environ.get("ASSIST_LLM_BASE_URL", "").rstrip("/")
    model = os.environ.get("CHAT_MODEL_MODEL") or os.environ.get("ASSIST_LLM_MODEL", "")
    key = os.environ.get("ASSIST_LLM_API_KEY", "")
    model = model.strip()
    if not base or not model or not key:
        return "unconfigured", None
    try:
        u = urlsplit(base)
        if u.username or u.password or u.query or u.fragment or u.path.rstrip("/") != "/v1":
            return "unconfigured", None
        local = u.hostname in ("localhost", "127.0.0.1", "::1")
        if not local and u.scheme != "https":
            return "unconfigured", None
    except ValueError:
        return "unconfigured", None
    return "ready", {"base": base, "model": model, "key": key, "local": local,
                     "official": "api.deepseek.com" in base}


def available() -> bool:
    return settings()[0] == "ready"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise OSError("redirect_rejected")


def _http(cfg: dict, messages: list) -> str:
    body = {"model": cfg["model"], "messages": messages, "temperature": 0.3,
            "stream": False, "max_tokens": 700,
            "response_format": {"type": "json_object"}}
    if cfg["official"]:
        body["thinking"] = {"type": "disabled"}
    req = urllib.request.Request(
        cfg["base"] + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + cfg["key"]},
        method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    with opener.open(req, timeout=MAX_SECONDS) as r:
        raw = r.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise OSError("response_too_large")
    data = json.loads(raw)
    content = data["choices"][0]["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        raise OSError("empty_content")
    return content


def _bounded(cfg: dict, messages: list) -> str:
    if not _SLOTS.acquire(blocking=False):
        raise OSError("busy")
    box: queue.Queue = queue.Queue(maxsize=1)

    def run():
        try:
            box.put((True, _http(cfg, messages)))
        except Exception:
            box.put((False, None))
        finally:
            _SLOTS.release()

    threading.Thread(target=run, daemon=True, name="chat-model").start()
    try:
        ok, value = box.get(timeout=MAX_SECONDS)
    except queue.Empty:
        raise OSError("timeout") from None
    if not ok:
        raise OSError("transport_error")
    return value


def _clean(value, limit: int, count: int) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for x in value:
        if isinstance(x, str):
            t = x.strip()
            if t:
                out.append(t[:limit])
        if len(out) >= count:
            break
    return out


def _parse(raw: str) -> dict | None:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if "{" in text:
            text = text[text.find("{"):text.rfind("}") + 1]
    try:
        obj = json.loads(text)
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict):
        return None
    reply = obj.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        return None
    risk = obj.get("risk")
    if risk not in ("L1", "L2"):
        risk = "L1" if any(k in reply for k in ("跌倒", "胸痛", "喘不上", "出血", "意识")) else "L2"
    basis = []
    for b in (obj.get("basis") or [])[:3]:
        if isinstance(b, dict) and isinstance(b.get("text"), str) and b["text"].strip():
            kind = b.get("type") if b.get("type") in ("profile", "memory", "record", "kb", "case") else "profile"
            basis.append({"type": kind, "text": b["text"].strip()[:24]})
    return {
        "reply": reply.strip()[:160],
        "actions": _clean(obj.get("actions"), 40, 3),
        "question": (obj.get("question") or "").strip()[:40] if isinstance(obj.get("question"), str) else "",
        "risk": risk,
        "basis": basis,
    }


def compose(materials: dict) -> dict | None:
    """materials: {utterance, context, profile, memories[], records[], kb[], cases[]} 由调用方组装并脱敏。"""
    status, cfg = settings()
    if status != "ready" or cfg is None:
        return None
    payload = {
        "老人说的话": (materials.get("utterance") or "")[:400],
        "当时情境": (materials.get("context") or "")[:200],
        "老人档案": (materials.get("profile") or "")[:600],
        "个人记忆": [str(x)[:80] for x in (materials.get("memories") or [])[:8]],
        "最近记录": [str(x)[:80] for x in (materials.get("records") or [])[:5]],
        "已核实知识": [str(x)[:200] for x in (materials.get("kb") or [])[:3]],
        "相似案例": [str(x)[:120] for x in (materials.get("cases") or [])[:3]],
    }
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    t0 = time.time()
    try:
        raw = _bounded(cfg, messages)
    except Exception:
        return None
    parsed = _parse(raw)
    if parsed is None:
        return None
    parsed["model"] = {"status": "used", "model": cfg["model"], "latency_ms": int((time.time() - t0) * 1000)}
    return parsed


def public_status() -> dict:
    status, cfg = settings()
    return {"status": status, "available": status == "ready",
            "model": (cfg or {}).get("model"),
            "note": "对话层：只接收服务端组装的材料，不接收档案原文以外的身份信息；失败时降级为规则/知识库结果。"}
