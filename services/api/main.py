"""智语 v2 · API 入口（FastAPI）。S1：认证/账号/档案/审计。"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core import db
from core.config import web_origins
from core.errors import AuthError, ConflictError, ForbiddenError
from modules import accounts, assist, auth, chat, compliance, events, intent, knowledge, persons, qa, sandbox, takeover, usage, voice
from modules import audit as audit_mod


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = db.connect()
    try:
        db.migrate(conn)
    finally:
        conn.close()
    yield


app = FastAPI(title="zhiyu-api", version="2.0.0-s1", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=web_origins(),
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["content-type"],
    allow_credentials=True,
)

app.include_router(auth.router)
app.include_router(accounts.router)
app.include_router(persons.router)
app.include_router(knowledge.router)
app.include_router(assist.router)
app.include_router(intent.router)
app.include_router(events.router)
app.include_router(compliance.router)
app.include_router(voice.router)
app.include_router(sandbox.router)
app.include_router(takeover.router)
app.include_router(audit_mod.router)
app.include_router(usage.router)
app.include_router(qa.router)
app.include_router(chat.router)


@app.exception_handler(AuthError)
async def auth_error(request: Request, exc: AuthError) -> JSONResponse:
    return JSONResponse(status_code=401, content={"ok": False, "error": str(exc)})


@app.exception_handler(ForbiddenError)
async def forbidden_error(request: Request, exc: ForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=403, content={"ok": False, "error": str(exc)})


@app.exception_handler(ConflictError)
async def conflict_error(request: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"ok": False, "error": str(exc), "need": "readback_ok"})


@app.exception_handler(ValueError)
async def value_error(request: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})


@app.exception_handler(LookupError)
async def lookup_error(request: Request, exc: LookupError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"ok": False, "error": str(exc)})


# 422 说人话：护理员/管理员看到的应该是"床号太长了"，不是 {"detail":[{"loc":["body","bed_no"]...}]}
_FIELD_CN = {
    "name": "姓名", "preferred_name": "称呼", "bed_no": "床号", "note": "备注",
    "gender": "性别", "birth_year": "出生年份", "care_level": "照护等级",
    "mobility": "行动能力", "diet_texture": "饮食性状", "allergies": "过敏",
    "communication": "沟通方式", "emergency_name": "紧急联系人",
    "emergency_phone": "紧急联系电话", "admitted_on": "入住日期",
    "history": "病史", "dysphagia": "吞咽程度", "diet_taboo": "饮食禁忌",
    "username": "用户名", "password": "密码", "role": "角色", "display_name": "显示名",
    "person_id": "老人", "text": "内容", "content": "内容", "question": "问题",
    "transcript": "转写文字", "status": "状态", "days": "天数", "tip_id": "提示",
    "kind": "类型", "confidence": "置信度", "limit": "条数",
}
_TYPE_CN = {
    "missing": "必填", "string_too_long": "太长了", "string_too_short": "太短了",
    "string_type": "要填文字", "int_parsing": "要填数字", "int_type": "要填数字",
    "float_parsing": "要填数字", "bool_type": "要填是或否", "list_type": "要填列表",
    "dict_type": "格式不对", "greater_than_equal": "数值太小", "less_than_equal": "数值太大",
    "string_pattern_mismatch": "不在可选范围内", "too_long": "条数太多",
    "enum": "不在可选范围内", "literal_error": "不在可选范围内",
}


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    parts: list[str] = []
    for err in exc.errors()[:4]:
        loc = [str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path")]
        field = next((x for x in reversed(loc) if not x.isdigit()), "")
        label = _FIELD_CN.get(field, field or "提交的内容")
        parts.append(f"{label}：{_TYPE_CN.get(err.get('type', ''), '格式不对')}")
    return JSONResponse(status_code=422, content={
        "ok": False,
        "error": "；".join(parts) or "提交的内容不合要求",
        "fields": [str(e.get("loc", ("",))[-1]) for e in exc.errors()[:4]],
    })


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "zhiyu-api-v2", "stage": "S12", "db": str(db.db_path())}