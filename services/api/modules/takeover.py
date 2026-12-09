"""S6 接手视图：一屏看完某老人的已验证经验（含适用/排除条件）、已确认记录与待跟进。
只读汇总，不产生新判断；认领/办结仍走 events 的留痕端点。无评分、无排名。"""
from fastapi import APIRouter, Depends

from core import db
from core.auth import get_account, require_password_changed
from core.safety import STOP_WHEN
from modules import events, intent, knowledge, persons

router = APIRouter(prefix="/api", tags=["takeover"])


def _norm(text: str) -> str:
    return "".join(ch for ch in text if not ch.isspace() and ch not in "，。！？、；：,.!?;:")


def _bigrams(text: str) -> set[str]:
    clean = _norm(text)
    return {clean[i:i + 2] for i in range(len(clean) - 1)}


def _same_source(tip_content: str, case_actions: list[str]) -> bool:
    """同源判定：做法文本与某已确认案例动作的 bigram  containment ≥0.85（短的一方被覆盖）。
    只影响展示去重，不改数据；阈值宁松勿误并独立做法。"""
    tg = _bigrams(tip_content)
    if not tg:
        return False
    for act in case_actions:
        ag = _bigrams(act)
        if not ag:
            continue
        if len(tg & ag) / min(len(tg), len(ag)) >= 0.85:
            return True
    return False


def takeover_view(conn, person_id: str) -> dict:
    row = conn.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
    if row is None:
        raise ValueError("请选择有效的老人档案")
    tips = conn.execute(
        "SELECT * FROM tip WHERE person_id = ? AND status = 'confirmed' ORDER BY updated_at DESC, id",
        (person_id,)).fetchall()
    confirmed_cases = conn.execute(
        "SELECT * FROM elder_case WHERE person_id = ? AND status = 'confirmed' "
        "ORDER BY weight_real DESC, updated_at DESC, id", (person_id,)).fetchall()
    cases = confirmed_cases[:5]
    case_actions = [c["action"] or "" for c in confirmed_cases]
    # 单一来源：与已确认案例动作同源的做法并入案例库展示，顶部卡不重复列。
    tips = [t for t in tips if not _same_source(t["content"], case_actions)]
    ho = events._handover(conn, person_id)
    return {
        "person": persons._public(row),
        "verified_tips": [{**knowledge._public(t, knowledge._latest_review(conn, t["id"])),
                           "stop_when": STOP_WHEN} for t in tips],
        "top_cases": [intent._case_public(conn, c) for c in cases],
        "events": ho["events"][:20],
        "open_followups": ho["open_followups"],
        "closed_followups": ho["closed_followups"],
        "policy": "接手先看已验证的做法和已确认的记录；适用与排除条件每次都要重新核对。"
                  "待跟进认领/办结会留痕，原记录不改。与案例同源的做法已在案例库展示，不重复列。",
    }


@router.get("/persons/{person_id}/takeover")
def takeover(person_id: str, account: dict = Depends(require_password_changed)) -> dict:
    conn = db.connect()
    try:
        return takeover_view(conn, person_id)
    finally:
        conn.close()
