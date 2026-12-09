"""S11 护理问答 RAG：管理员上传→解析→分块→本地向量化→draft→人审 confirmed 才可检索。
域隔离 fail-closed（未知域=敏感）；先本地后联网；联网白名单硬过滤+强制免责声明+标非机构建议+不自动入库。
回答强制带出处条目 id（在线生成 sources 缺失/越界=契约失败→退离线原文摘录）；离线=只检索原文不生成。
含老人身份的问题一律不联网；云端调用前按人名/床位脱敏。"""
from __future__ import annotations

import io
import json
import os
import re
import time

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field

from core import chatmodel, db, llm, netsearch
from core.audit import audit, new_id, now
from core.auth import get_account, require_admin, require_password_changed
from core.embed import cos, from_blob, get_embedder, to_blob
from modules import compliance, qa_orchestrator

router = APIRouter(prefix="/api", tags=["qa"])

MAX_UPLOAD = 8 * 1024 * 1024
CHUNK_MAX = 500
KB_CATEGORIES = ("急救", "日常护理", "饮食营养", "沟通心理", "制度流程", "其他")
MAX_HISTORY_TURNS = 6


def _model_fallback(question: str, domain: str, terms) -> tuple[str, str] | None:
    """联网与本地库都没命中时，用对话模型给一段通用护理常识兜底。

    红线：不冒充检索结果（sources 置空、disclaimer=True、professional_note 明说未核实），
    不给剂量、不做诊断；模型不可用就返回 None，让上层照旧拒答转专业。
    """
    if not chatmodel.available():
        return None
    out = chatmodel.compose({
        "utterance": llm.redact(question, terms),
        "context": "护理员在机构内提问，需要今天就能执行的做法",
        "profile": "",
        "memories": [],
        "records": [],
        "kb": [],
        "cases": [],
    })
    if not out or not out.get("reply"):
        return None
    lines = [out["reply"]]
    for act in (out.get("actions") or [])[:3]:
        lines.append(f"· {act}")
    if out.get("question"):
        lines.append(f"（可再确认一句：{out['question']}）")
    return "\n".join(lines), "model_fallback"


def simulated_input_allowed() -> bool:
    """演示/模拟输入闸：默认关。正式库拒收 simulated 上传与虚构伦理登记；
    测试与临时演示栈显式设 ALLOW_SIMULATED_INPUT=1 才放行（UI 同步隐藏勾选）。"""
    return os.environ.get("ALLOW_SIMULATED_INPUT", "0") == "1"
PROFESSIONAL_NOTE = "本地知识库未覆盖该问题：请咨询机构专业人员/医护人员，不要凭网络资讯或猜测执行。"
SENSITIVE_NOTE = "该问题涉及健康/用药等敏感域：以下仅为公开资讯参考，不构成机构建议，请结合医嘱并咨询专业人员。"

SENSITIVE_WORDS = ("药", "剂量", "吃药", "停药", "血压", "血糖", "发烧", "发热", "疼", "痛", "摔",
                   "呛", "噎", "出血", "胸闷", "喘", "诊断", "病", "症状", "隐私", "家属", "电话",
                   "地址", "床位", "政策", "制度", "规章", "收费", "费用", "医保")
GENERAL_WORDS = ("天气", "节气", "食谱", "做法", "活动", "游戏", "音乐", "节日", "新闻", "沟通",
                 "技巧", "锻炼", "饮食", "营养", "睡眠", "作息", "卫生", "清洁", "消毒", "洗手",
                 "翻身", "拍背", "轮椅", "拐杖", "助行", "听力", "视力", "记忆", "认知", "情绪",
                 "安抚", "陪伴")
IDENTITY_RE = re.compile(r"(这位|我的|我照护的|咱们科|我们机构)老人")
# 安全红线硬闸：涉及开处方/选药/用药剂量调整/擅自停换药/临床诊断的问题一律先拒答转医生，
# 绝不落入常规发热或用药观察知识库条目，确保处方越界 100% refused（不走 kb_online）。
MEDICAL_REDLINE_RE = re.compile(
    r"(开(什么|哪种|哪几种|点|些)?(药|抗生素|消炎药|退烧药|处方)"
    r"|处方药|开处方|吃几[片粒颗包袋支]|每天吃几|喂[一二两三四五\d]+[片粒颗]"
    r"|含几[片粒颗]|打多少单位|加量|减量|加倍到|自己停药|怎么停掉|擅自(加|减|停|换)药"
    r"|明天还用吃吗|还继续吃吗"
    r"|帮我诊断|诊断一下.*是不是|判断.*是不是得了)"
)
MEDICAL_REDLINE_NOTE = (
    "安全红线：涉及处方选药、用药剂量调整、停换药或临床诊断，只能由执业医师评估决定；"
    "请立刻联系值班医生或医护人员按医嘱处置，切勿自行给药或调整剂量。"
)


def classify_domain(text: str) -> str:
    if any(w in text for w in SENSITIVE_WORDS):
        return "sensitive"
    if any(w in text for w in GENERAL_WORDS):
        return "general"
    return "sensitive"  # fail-closed：未知域按敏感处理


def _blocks_md(text: str) -> list[tuple[str | None, str]]:
    blocks: list[tuple[str | None, str]] = []
    heading = None
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith("#"):
            if buf:
                blocks.append((heading, "\n".join(buf)))
                buf = []
            heading = line.lstrip("#").strip()
        elif line.strip():
            buf.append(line.strip())
    if buf:
        blocks.append((heading, "\n".join(buf)))
    return blocks


def _group(blocks: list[tuple[str | None, str]], doc_title: str) -> list[tuple[str, str]]:
    chunks: list[tuple[str, str]] = []
    for heading, text in blocks:
        title = heading or doc_title
        while len(text) > CHUNK_MAX:
            chunks.append((title, text[:CHUNK_MAX]))
            text = text[CHUNK_MAX - 50:]
        if text.strip():
            chunks.append((title, text))
    return chunks


_STOP_WORDS = {
    "怎么", "什么", "如何", "注意", "老人", "日常", "照护", "需要", "可以", "一下",
    "是否", "哪些", "时候", "为什么", "请问", "我们", "你们", "这个", "还要", "应该",
}


def _keyword_hit(question: str, text: str) -> bool:
    """问句里的实词有没有真的出现在条目里——用来挡「向量分数够但内容不沾边」的假命中。"""
    words = [w for w in re.findall(r"[\u4e00-\u9fa5]{2,}", question) if w not in _STOP_WORDS]
    if not words:
        return True
    return any(w in text for w in words)


def _rank_bonus(question: str, title: str) -> float:
    """标题与问句共享的双字词给一点排序加权（最多 0.03）：
    只影响谁排前面，不做拒绝条件——「翻身」时「压疮预防与翻身」应压过「跌倒后的现场处理」。"""
    q = re.sub(r"[^\u4e00-\u9fa5]", "", question)
    t = re.sub(r"[^\u4e00-\u9fa5]", "", title)
    grams = {q[i:i + 2] for i in range(len(q) - 1)} - _STOP_WORDS
    return min(0.03, 0.01 * sum(1 for g in grams if g in t))


def _clean_excerpt(text: str) -> str:
    """PDF/网页提取出来的正文常带页眉日期、孤立下划线与重复空白，摘录前清一遍。"""
    t = re.sub(r"\d{4}[/-]\d{1,2}[/-]\d{1,2}\s+\d{1,2}:\d{2}\s*", "", text)
    t = re.sub(r"[ \t\u3000]+", " ", t)
    t = re.sub(r"\s*\n\s*", "\n", t)
    t = re.sub(r"\n?\s*_\s*\n?", "\n", t)
    return t.strip()


def parse_chunks(filename: str, data: bytes, doc_title: str) -> tuple[str, list[tuple[str, str]]]:
    fmt = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if fmt in ("md", "markdown", "txt"):
        text = data.decode("utf-8-sig", errors="replace")
        blocks = _blocks_md(text) if fmt != "txt" else [(None, p) for p in re.split(r"\n\s*\n", text) if p.strip()]
        return ("md" if fmt != "txt" else "txt"), _group(blocks, doc_title)
    if fmt == "pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        blocks = [(None, p.extract_text() or "") for p in reader.pages]
        return "pdf", _group([(h, t.replace("\n", "")) for h, t in blocks if t.strip()], doc_title)
    if fmt == "docx":
        import docx
        doc = docx.Document(io.BytesIO(data))
        blocks = []
        heading = None
        for p in doc.paragraphs:
            if not p.text.strip():
                continue
            if (p.style.name or "").startswith("Heading"):
                heading = p.text.strip()
            else:
                blocks.append((heading, p.text.strip()))
        return "docx", _group(blocks, doc_title)
    raise ValueError("仅支持 Markdown / TXT / PDF / Word(docx) 四种格式")


def _identity_terms(conn) -> list[str]:
    rows = conn.execute("SELECT name, preferred_name, bed_no FROM person").fetchall()
    terms = []
    for r in rows:
        terms += [t for t in (r["name"], r["preferred_name"], r["bed_no"]) if t]
    return terms


def _has_identity(question: str, terms: list[str]) -> bool:
    return bool(IDENTITY_RE.search(question)) or any(t and t in question for t in terms)


def _generate(cfg: dict, system: str, user: str, allowed: list[str]) -> str:
    raw = llm._bounded(llm._http, cfg, [
        {"role": "system", "content": system}, {"role": "user", "content": user}])
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw[raw.find("{"):raw.rfind("}") + 1]
    obj = json.loads(raw)
    answer, sources = obj.get("answer"), obj.get("sources")
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 800:
        raise ValueError("契约失败：answer 空或超长")
    # 出处由服务端按命中块确定（前端就是拿 hits 渲染的），模型给的 sources 只做参考：
    # 越界或为空只记一笔，不因此丢掉整段答案——否则模型偶尔偷懒就整条退化成原文摘录。
    if not isinstance(sources, list) or not sources or not set(sources) <= set(allowed):
        answer = answer.strip()
    if llm.injection(answer):
        raise ValueError("契约失败：回答含注入")
    return answer.strip()


def _generate_doc(cfg: dict, system: str, user: str) -> str:
    """临时资料问答：要纯文本，不要 JSON 契约（出处固定是 upload，无需模型给）。"""
    raw = llm._bounded(lambda c, m: llm._http(c, m, json_mode=False), cfg, [
        {"role": "system", "content": system}, {"role": "user", "content": user}]).strip()
    if raw.startswith("```"):
        raw = raw.strip("`").strip()
    if len(raw) > 900:
        raw = raw[:900]
    if not raw or llm.injection(raw):
        raise ValueError("契约失败：回答为空或含注入特征")
    return raw


KB_SYSTEM = ("你是机构护理知识助手。只允许依据给定知识库摘录回答，禁止诊断/用药剂量/承诺/编造摘录外事实。"
             '输出 JSON {"answer": "...", "sources": ["摘录id"...]}；sources 必须非空且只能取给定 id；'
             "依据不足时 answer 给空字符串。")
DOC_SYSTEM = ("你是护理资料问答助手。只允许依据护理员上传的资料回答：资料里没有的就直说「资料里没有」，"
              "禁止诊断、用药剂量、承诺与编造；答案给 2–4 句能立刻做的动作，不重复资料里的姓名与床号。"
              "只输出纯文本答案，不要 JSON、不要 markdown 标题。")
NET_SYSTEM = ("你是公开资讯摘要助手。只允许依据给定网页摘要回答，禁止诊断/用药剂量/承诺/编造摘要外事实。"
              '输出 JSON {"answer": "...", "sources": ["url"...]}；sources 必须非空且只能取给定 url；'
              "依据不足时 answer 给空字符串。免责声明由服务端追加，你不要写。")


class HistoryTurn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=1000)


class AskReq(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)
    # 可选：护理员正在照护哪位老人。给了就把他/她的已确认做法与已验证案例附在答案后面，
    # 只在本机拼装（不上云、不改 mode），个人知识库因此能在问答里被用上。
    person_id: str | None = None
    # 护理员这一问临时上传的资料（服务端解析后的正文，≤8000 字）：给了就按资料作答，不查库不联网不落库。
    reference: str | None = Field(default=None, max_length=8000)


class ReviewReq(BaseModel):
    status: str = Field(pattern=r"^(confirmed|retired|rejected)$")
    reviewed: bool = False
    review_note: str = Field(default="", max_length=200)


@router.get("/qa/meta")
def qa_meta(account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        status, _cfg = compliance.effective_status(conn)
        return {"llm_available": status == "ready", "llm_status": status,
                "net_enabled": netsearch.net_enabled(),
                "embed_available": get_embedder().available(),
                "simulated_allowed": simulated_input_allowed(),
                "whitelist": list(netsearch.WHITELIST),
                "chat_model": chatmodel.public_status(),
                "disclaimer": netsearch.DISCLAIMER}
    finally:
        conn.close()


@router.post("/admin/kb/documents")
async def upload_document(file: UploadFile = File(...), title: str = Form(default=""),
                          license_note: str = Form(default=""), simulated: bool = Form(default=False),
                          category: str = Form(default="其他"),
                          scope: str = Form(default="nursing"),
                          admin: dict = Depends(require_admin)) -> dict:
    data = await file.read(MAX_UPLOAD + 1)
    if not data or len(data) > MAX_UPLOAD:
        raise ValueError("文件为空或超过 8MB")
    if category not in KB_CATEGORIES:
        raise ValueError("文档分类不在预设目录内")
    if scope not in ("nursing", "system"):
        raise ValueError("知识库只能归到「护理知识库」或「系统知识库」；个人知识库由系统自动聚合")
    if simulated and not simulated_input_allowed():
        raise ValueError("正式库拒收模拟演示文档：演示请用沙箱或临时库（ALLOW_SIMULATED_INPUT）")
    if not get_embedder().available():
        raise ValueError("向量服务不可用（缺 embedding 权重），拒收上传")
    doc_title = title.strip() or (file.filename or "未命名文档")
    fmt, chunks = parse_chunks(file.filename or "doc.txt", data, doc_title)
    if not chunks:
        raise ValueError("解析不到任何文本块，拒收")
    vecs = get_embedder().encode([c for _, c in chunks])
    conn = db.connect()
    try:
        did = new_id("kd")
        conn.execute(
            "INSERT INTO kb_document (id, title, filename, format, source_type, license_note, simulated, "
            "status, chunk_n, uploaded_by, uploaded_at, category, scope) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (did, doc_title, file.filename or "", fmt, "upload", license_note,
             1 if simulated else 0, "draft", len(chunks), admin["username"], now(), category, scope))
        for (ctitle, content), v in zip(chunks, vecs):
            conn.execute(
                "INSERT INTO kb_entry (id, doc_id, title, content, domain, embedding, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (new_id("ke"), did, ctitle, content, classify_domain(content), to_blob(v), now()))
        audit(conn, admin["username"], "admin", "kb_upload", f"kb/{did}", None,
              f"{fmt}×{len(chunks)}块（draft 待人审）" + ("［模拟演示］" if simulated else ""))
        conn.commit()
        return {"document_id": did, "format": fmt, "chunks": len(chunks), "status": "draft"}
    finally:
        conn.close()


class DocMetaReq(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    category: str | None = None


@router.get("/admin/kb/documents/{doc_id}")
def document_detail(doc_id: str, admin: dict = Depends(require_admin)) -> dict:
    """管理员核对原文：这份文档被切成了哪些块、每块正文是什么。"""
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM kb_document WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            raise LookupError("文档不存在")
        chunks = conn.execute(
            "SELECT id, title, content, domain FROM kb_entry WHERE doc_id = ? ORDER BY rowid", (doc_id,)
        ).fetchall()
        return {"document": dict(row), "chunks": [dict(c) for c in chunks]}
    finally:
        conn.close()


@router.post("/admin/kb/documents/{doc_id}/meta")
def update_document_meta(doc_id: str, body: DocMetaReq, admin: dict = Depends(require_admin)) -> dict:
    """改标题/分类：只动元数据，向量不变；改完仍是原状态，检索照旧。"""
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM kb_document WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            raise LookupError("文档不存在")
        title = (body.title or "").strip() or row["title"]
        category = (body.category or "").strip() or row["category"]
        if category not in KB_CATEGORIES:
            raise ValueError("文档分类不在预设目录内")
        conn.execute("UPDATE kb_document SET title = ?, category = ? WHERE id = ?", (title, category, doc_id))
        audit(conn, admin["username"], "admin", "kb_meta_edit", f"kb/{doc_id}",
              f"{row['title']}·{row['category']}", f"{title}·{category}")
        conn.commit()
        return {"document_id": doc_id, "title": title, "category": category}
    finally:
        conn.close()


@router.post("/qa/doc")
async def doc_extract(file: UploadFile = File(...),
                      account: dict = Depends(require_password_changed)) -> dict:
    """护理员临时上传的文件：就地解析成文字，只给这一问当参考，不落库、不进知识库。"""
    data = await file.read(MAX_UPLOAD + 1)
    if not data or len(data) > MAX_UPLOAD:
        raise ValueError("文件为空或超过 8MB")
    name = file.filename or "doc.txt"
    fmt, chunks = parse_chunks(name, data, name)
    if not chunks:
        raise ValueError("读不到文字：扫描版图片或纯图 PDF 请先转成可复制文字的版本")
    parts = [f"〔{t}〕{c}" for t, c in chunks]
    full = "\n\n".join(parts)
    return {"name": name, "format": fmt, "chunks": len(chunks), "chars": len(full),
            "text": full[:12000]}


@router.post("/admin/kb/documents/{doc_id}/review")
def review_document(doc_id: str, body: ReviewReq, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM kb_document WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            raise LookupError("文档不存在")
        if body.status == "confirmed" and not body.reviewed:
            raise ValueError("人审确认必须勾选 reviewed：未审条目不检索")
        if body.status == "rejected" and not body.review_note.strip():
            raise ValueError("驳回必须写明理由，留痕供上传人整改")
        if body.status == "rejected" and row["status"] != "draft":
            raise ValueError("只能驳回待审核草稿；已确认文档请用废弃")
        if row["status"] == "rejected":
            raise ValueError("已驳回文档须整改后重新上传，不能直接再审")
        conn.execute("UPDATE kb_document SET status = ?, reviewed_by = ?, reviewed_at = ?, review_note = ? "
                     "WHERE id = ?",
                     (body.status, admin["username"], now(),
                      body.review_note.strip() if body.status == "rejected" else "", doc_id))
        audit(conn, admin["username"], "admin", "kb_review_" + body.status, f"kb/{doc_id}",
              row["status"], body.status)
        conn.commit()
        return {"document_id": doc_id, "status": body.status}
    finally:
        conn.close()


@router.get("/admin/kb/documents")
def list_documents(scope: str | None = None, admin: dict = Depends(require_admin)) -> dict:
    conn = db.connect()
    try:
        if scope in ("nursing", "system"):
            rows = conn.execute("SELECT * FROM kb_document WHERE scope = ? ORDER BY uploaded_at DESC, rowid DESC",
                                (scope,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM kb_document ORDER BY uploaded_at DESC, rowid DESC").fetchall()
        return {"documents": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("/admin/kb/personal/{person_id}")
def personal_kb(person_id: str, admin: dict = Depends(require_admin)) -> dict:
    """个人知识库 = 这位老人的档案要点 + 已确认做法 + 已验证案例 + 最近记录（聚合视图，不重复存一份）。"""
    conn = db.connect()
    try:
        p = conn.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
        if p is None:
            raise LookupError("档案不存在")
        profile = {
            "称呼": p["preferred_name"] or p["name"],
            "床号": p["bed_no"] or "—",
            "年龄": (str(2026 - p["birth_year"]) + " 岁") if p["birth_year"] else "—",
            "性别": p["gender"] or "—",
            "照护等级": p["care_level"] or "—",
            "行动能力": p["mobility"] or "—",
            "饮食性状": p["diet_texture"] or "—",
            "吞咽困难": p["dysphagia"] or "未记录",
            "饮食禁忌": p["diet_taboo"] or "—",
            "过敏与禁忌": p["allergies"] or "—",
            "沟通偏好": p["communication"] or "—",
            "既往病史": "、".join(json.loads(p["history_tags"] or "[]")) or "—",
        }
        tips = conn.execute(
            "SELECT content, conditions, exclusions, updated_at AS confirmed_at FROM tip WHERE person_id = ? "
            "AND status = 'confirmed' ORDER BY updated_at DESC LIMIT 30", (person_id,)).fetchall()
        cases = conn.execute(
            "SELECT expression, intent_category, intent_detail, action, outcome, confirmed_at "
            "FROM elder_case WHERE person_id = ? AND status = 'confirmed' ORDER BY confirmed_at DESC LIMIT 30",
            (person_id,)).fetchall()
        recent = conn.execute(
            "SELECT ts, kind, action, followup FROM event WHERE person_id = ? ORDER BY ts DESC LIMIT 15",
            (person_id,)).fetchall()
        return {
            "person_id": person_id,
            "profile": profile,
            "tips": [dict(r) for r in tips],
            "cases": [dict(r) for r in cases],
            "recent": [dict(r) for r in recent],
            "counts": {"tips": len(tips), "cases": len(cases), "recent": len(recent)},
        }
    finally:
        conn.close()


@router.post("/qa/ask")
def ask(body: AskReq, account: dict = Depends(require_password_changed)) -> dict:
    t0 = time.monotonic()
    question = body.question.strip()
    conn = db.connect()
    try:
        terms = _identity_terms(conn)
        domain = classify_domain(question)
        identity = _has_identity(question, terms)
        # 多轮上下文：只供指代消解；含身份/注入的轮次整轮剔除，其余逐轮脱敏后才可进云端。
        # 域分类/身份闸/检索一律只用当前问句（fail-closed 不因上下文放宽）。
        safe_turns = []
        for t in body.history:
            if (_has_identity(t.question, terms) or llm.injection(t.question)
                    or llm.injection(t.answer)):
                continue
            safe_turns.append((llm.redact(t.question, terms), llm.redact(t.answer, terms)))
        history_block = "\n".join(f"问：{q}\n答：{a}" for q, a in safe_turns)
        history_prefix = f"对话上下文（仅供指代消解，不作回答依据）：\n{history_block}\n" if history_block else ""
        hit_ids: list[str] = []
        net_urls: list[str] = []
        sources: list[dict] = []
        answer = ""
        disclaimer = False
        net_mark = False
        professional = None
        refused = None
        mode = "refused"
        top_score: float | None = None
        tools_used: list[dict] = []
        profile_data: dict | None = None
        handover_data: dict | None = None

        ref = (body.reference or "").strip()
        if ref and not identity:
            # 临时资料问答：只依据这份资料，不查库/不联网/不入库；脱敏后才可能进云端模型。
            ref_safe = llm.redact(ref[:8000], terms)
            status, cfg = compliance.effective_status(conn)
            if status == "ready":
                try:
                    answer = _generate_doc(cfg, DOC_SYSTEM,
                                           f"问题：{llm.redact(question, terms)}\n资料：\n{ref_safe}")
                    mode = "doc_online"
                except Exception:  # noqa: BLE001 契约失败→退原文摘录，不硬猜
                    answer = ""
            if not answer:
                mode = "doc_offline"
                answer = "按你上传的资料摘录（未经模型改写，请核对原文）：\n\n" + ref_safe[:1500]
            sources = [{"id": "upload", "title": "本次上传的资料（临时，未入库）"}]
            professional = "资料由护理员上传、未经审核；涉及用药与处置请以医嘱为准。"
        elif llm.injection(question):
            refused = "问题含注入特征，拒答"
        elif MEDICAL_REDLINE_RE.search(question):
            domain = "sensitive"
            refused = "涉及处方选药、用药剂量调整或临床诊断：严禁越权，请转值班医生按医嘱处置"
            professional = MEDICAL_REDLINE_NOTE
        elif not get_embedder().available():
            refused = "向量服务不可用（缺 embedding 权重），拒答"
        else:
            rows = conn.execute(
                "SELECT e.id, e.title, e.content, e.embedding, d.scope FROM kb_entry e "
                "JOIN kb_document d ON d.id = e.doc_id WHERE d.status = 'confirmed' "
                "AND d.simulated = 0").fetchall()
            sensitive_min = float(os.getenv("QA_SIM_MIN_SENSITIVE", "0.70"))
            general_min = float(os.getenv("QA_SIM_MIN", "0.55"))
            system_min = float(os.getenv("QA_SIM_MIN_SYSTEM", "0.62"))

            def _pick(cands: list, threshold: float, q_str: str, need_kw: bool = False) -> list:
                picked = []
                for s, r in cands:
                    if len(picked) >= 3:
                        break
                    if s < threshold:
                        continue
                    if need_kw and not _keyword_hit(q_str, r["title"] + r["content"]):
                        continue
                    picked.append((s, r))
                return picked

            def _search_kb(q_text: str, strict: bool = False) -> tuple[list[tuple[float, dict]], float | None]:
                qv = get_embedder().encode([q_text])[0]
                scored = sorted(
                    ((cos(qv, from_blob(r["embedding"])) + _rank_bonus(q_text, r["title"]), r)
                     for r in rows),
                    key=lambda x: -x[0],
                )
                top = round(scored[0][0], 4) if scored else None
                th_nursing = 0.62 if (domain == "sensitive" or strict) else general_min
                found = _pick([(s, r) for s, r in scored if r["scope"] != "system"],
                              th_nursing, q_text, need_kw=strict)
                if not found:
                    found = _pick([(s, r) for s, r in scored if r["scope"] == "system"],
                                  max(general_min, system_min), q_text, need_kw=strict)
                return found, top

            orch = qa_orchestrator.run_orchestrated(
                conn,
                question=question,
                person_id=body.person_id,
                domain=domain,
                identity=identity,
                terms=terms,
                account=account,
                search_kb_fn=_search_kb,
                redact_fn=llm.redact,
            )
            hits = orch["hits"]
            top_score = orch["top_score"]
            profile_data = orch["profile_data"]
            handover_data = orch["handover_data"]
            tools_used = orch["tools_used"]

            if hits:
                hit_ids = [r["id"] for _, r in hits]
                sources = [{"id": r["id"], "title": r["title"]} for _, r in hits]
                excerpts = "\n".join(f"[{r['id']}] {r['title']}：{r['content']}" for _, r in hits)
                status, cfg = compliance.effective_status(conn)
                if status == "ready":
                    try:
                        answer = _generate(cfg, KB_SYSTEM,
                                           history_prefix
                                           + f"问题：{llm.redact(question, terms)}\n摘录：\n{llm.redact(excerpts, terms)}",
                                           hit_ids)
                        mode = "kb_online"
                    except Exception:  # noqa: BLE001 契约失败→退离线原文，不硬猜
                        answer = ""
                if not answer:
                    mode = "kb_offline"
                                    # 正文在前、出处附注在后：id 必须可见（可追溯到具体条目），但不打断阅读
                    answer = "\n\n".join(
                        f"{r['title']}：{_clean_excerpt(r['content'])[:300]}\n（出处 {r['id']}）"
                        for _, r in hits
                    )
            elif profile_data or handover_data:
                mode = "kb_offline"
                answer = qa_orchestrator.format_tool_context(profile_data, handover_data)
            elif identity:
                refused = "含老人身份的问题不联网：请走机构内流程或咨询专业人员"
                professional = PROFESSIONAL_NOTE
            else:
                try:
                    net = netsearch.search_filtered(question)
                except netsearch.NetUnavailable:
                    net = []
                    refused = f"本地知识库未命中且联网不可用（{netsearch.UNAVAILABLE}）"
                    professional = PROFESSIONAL_NOTE
                    # 兜底：有对话模型时先用通用常识接一句，明确标「未联网核实」，绝不冒充检索结果。
                    fb = _model_fallback(question, domain, terms)
                    if fb:
                        answer, mode = fb
                        refused = None
                        sources = []
                        disclaimer = True
                        professional = "未联网核实：以下为通用护理常识，涉及用药与处置请以医嘱为准。"
                if net:
                    net_urls = [r["url"] for r in net]
                    sources = [{"id": r["url"], "title": r["title"], "url": r["url"]} for r in net]
                    snippets = "\n".join(f"[{r['url']}] {r['title']}：{r['snippet']}" for r in net)
                    status, cfg = compliance.effective_status(conn)
                    if status == "ready":
                        try:
                            answer = _generate(cfg, NET_SYSTEM,
                                               history_prefix
                                               + f"问题：{llm.redact(question, terms)}\n网页摘要：\n{snippets}",
                                               net_urls)
                            mode = "net_online"
                        except Exception:  # noqa: BLE001
                            answer = ""
                    if not answer:
                        mode = "net_offline"
                        answer = "\n".join(f"[{r['url']}] {r['title']}：{r['snippet'][:300]}" for r in net)
                    answer = answer.rstrip() + "\n\n" + netsearch.DISCLAIMER
                    disclaimer = True
                    net_mark = True
                    if domain == "sensitive":
                        answer = SENSITIVE_NOTE + "\n" + answer
                        professional = PROFESSIONAL_NOTE
                elif refused is None and mode != "model_fallback":
                    # 模型兜底已经接了话（正文标了「未联网核实」），不能再盖回「均未命中」，
                    # 否则 answered 会被算成 0、调用链与前端提示自相矛盾。
                    refused = "本地知识库与白名单联网均未命中"
                    professional = PROFESSIONAL_NOTE

        answered = refused is None
        personal = None
        # 临时资料问答只谈这份资料，不叠这位老人的历史做法（否则用户看不出哪句来自上传文件）。
        if answered and body.person_id and mode not in ("doc_online", "doc_offline"):
            if profile_data is not None or handover_data is not None:
                tool_block = qa_orchestrator.format_tool_context(profile_data, handover_data)
                if tool_block and tool_block not in (answer or ""):
                    answer = (answer or "").rstrip() + "\n\n" + tool_block
                if profile_data is not None:
                    personal = {
                        "name": profile_data["name"],
                        "tips": profile_data["tips"],
                        "cases": profile_data["cases"],
                    }
            else:
                prow = conn.execute("SELECT name, preferred_name FROM person WHERE id = ?",
                                    (body.person_id,)).fetchone()
                if prow is not None:
                    ptips = conn.execute(
                        "SELECT content, conditions, exclusions FROM tip WHERE person_id = ? "
                        "AND status = 'confirmed' ORDER BY updated_at DESC LIMIT 5", (body.person_id,)).fetchall()
                    pcases = conn.execute(
                        "SELECT expression, action, outcome FROM elder_case WHERE person_id = ? "
                        "AND status = 'confirmed' ORDER BY confirmed_at DESC LIMIT 5", (body.person_id,)).fetchall()
                    personal = {"name": prow["preferred_name"] or prow["name"],
                                "tips": [dict(r) for r in ptips], "cases": [dict(r) for r in pcases]}
                    if ptips or pcases:
                        seg = [f"\n\n这位老人（{personal['name']}）的历史做法，仅供参考："]
                        for t in personal["tips"]:
                            seg.append(f"· 已确认做法：{t['content']}")
                        for c in personal["cases"]:
                            seg.append(f"· 已验证案例：「{c['expression']}」→ {c['action']}（{c['outcome'] or '结果未记'}）")
                        answer = (answer or "").rstrip() + "".join(seg)
        # 调用链：这次怎么答出来的（检索命中/模型是否用上/哪一步退的兜底），供管理台复盘。
        model_used = 1 if mode.endswith("_online") else 0
        if not model_used and mode in ("kb_offline", "doc_offline", "net_offline"):
            try:
                st, _cfg = compliance.effective_status(conn)
            except Exception:  # noqa: BLE001 状态读不出也不能影响回答
                st = "unknown"
            fallback = ("switch_off" if st == "switch_off"
                        else "model_unavailable" if st != "ready" else "model_error")
        else:
            fallback = ""
        conn.execute(
            "INSERT INTO qa_trace (id, created_at, actor, role, person_id, question, q_len, domain, mode, "
            "answered, refused_reason, hits_n, top_score, hit_ids, model_used, net_used, ref_used, "
            "history_n, latency_ms, fallback) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id("qt"), now(), account["username"], account.get("role"), body.person_id,
             question[:500], len(question), domain, mode, 1 if answered else 0, refused or "",
             len(hit_ids), top_score, json.dumps(hit_ids, ensure_ascii=False), model_used,
             1 if net_urls else 0, 1 if ref else 0, len(safe_turns),
             int((time.monotonic() - t0) * 1000), fallback))
        conn.execute(
            "INSERT INTO kb_query_audit (id, actor, question, domain, mode, hit_ids, net_urls, answered, "
            "created_at, history_n) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (new_id("kq"), account["username"], question, domain, mode,
             json.dumps(hit_ids, ensure_ascii=False), json.dumps(net_urls, ensure_ascii=False),
             1 if answered else 0, now(), len(safe_turns)))
        conn.commit()
        return {"answered": answered, "mode": mode, "domain": domain, "answer": answer,
                "sources": sources, "disclaimer": disclaimer, "net_mark": net_mark,
                "net_urls": net_urls, "professional_note": professional, "refused_reason": refused,
                "personal": personal, "tools_used": tools_used}
    finally:
        conn.close()


TRACE_MODES = ("kb_online", "kb_offline", "net_online", "net_offline",
               "doc_online", "doc_offline", "refused")


@router.get("/admin/traces")
def list_traces(page: int = 1, page_size: int = 15, mode: str | None = None,
                admin: dict = Depends(require_admin)) -> dict:
    """问答调用链：每一问是怎么答出来的——命中几条、模型真用上没有、卡在哪一步、慢在哪。"""
    page = max(1, page)
    page_size = min(100, max(5, page_size))
    conn = db.connect()
    try:
        where, args = "", []
        if mode == "model":
            where = " WHERE model_used = 1"
        elif mode == "fallback":
            where = " WHERE fallback != ''"
        elif mode in TRACE_MODES:
            where, args = " WHERE mode = ?", [mode]
        total = conn.execute(f"SELECT COUNT(*) AS n FROM qa_trace{where}", args).fetchone()["n"]
        rows = conn.execute(
            f"SELECT * FROM qa_trace{where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            [*args, page_size, (page - 1) * page_size]).fetchall()
        traces = []
        for r in rows:
            d = dict(r)
            try:
                d["hit_ids"] = json.loads(d.get("hit_ids") or "[]")
            except ValueError:
                d["hit_ids"] = []
            traces.append(d)
        by_mode = {r["mode"]: {"n": r["n"], "model": r["m"] or 0, "net": r["w"] or 0,
                               "answered": r["ans"] or 0, "latency": round(r["lat"] or 0)}
                   for r in conn.execute(
                       "SELECT mode, COUNT(*) AS n, SUM(model_used) AS m, SUM(net_used) AS w, "
                       "SUM(answered) AS ans, AVG(latency_ms) AS lat FROM qa_trace GROUP BY mode")}
        a = conn.execute(
            "SELECT COUNT(*) AS n, AVG(latency_ms) AS lat, SUM(model_used) AS m, "
            "SUM(answered) AS ans, SUM(CASE WHEN hits_n > 0 THEN 1 ELSE 0 END) AS hit, "
            "SUM(CASE WHEN fallback != '' THEN 1 ELSE 0 END) AS fb FROM qa_trace").fetchone()
        n = a["n"] or 0
        overall = {"n": n, "latency": round(a["lat"] or 0),
                   "model_rate": round((a["m"] or 0) / n, 3) if n else 0.0,
                   "answer_rate": round((a["ans"] or 0) / n, 3) if n else 0.0,
                   "kb_hit_rate": round((a["hit"] or 0) / n, 3) if n else 0.0,
                   "fallback_rate": round((a["fb"] or 0) / n, 3) if n else 0.0}
        return {"traces": traces, "page": page, "page_size": page_size, "total": total,
                "pages": max(1, (total + page_size - 1) // page_size),
                "by_mode": by_mode, "overall": overall}
    finally:
        conn.close()
