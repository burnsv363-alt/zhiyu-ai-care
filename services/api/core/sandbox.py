"""练习沙箱隔离守卫（旧 demo_guard 纪律移植）：fail-closed。
标记缺失/不一致一律拒绝，绝不回退正式库；沙箱只接受 prac- 虚构编号；
沙箱库与正式库同 schema 但物理分离，练习数据不进正式记录与交接。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from core import db
from core.config import ROOT, db_path

PERSON_ID = re.compile(r"^prac-[a-z0-9-]{1,32}$")
NOTICE = ("虚构资料：沙箱里的人物、床位与记录都是编写的练习剧本，不是真实老人、真实事件。"
          "练习数据只存在沙箱库，不进正式记录、交接与审计。")


class SandboxIsolationError(ValueError):
    pass


def sandbox_path() -> Path:
    raw = os.environ.get("SANDBOX_DB_URL", "")
    if raw.startswith("sqlite:///"):
        return Path(raw.replace("sqlite:///", ""))
    return ROOT / "data" / "sandbox.db"


def marker_path() -> Path:
    p = sandbox_path()
    return p.parent / (p.stem + ".marker.json")


def check() -> Path:
    p = sandbox_path().resolve()
    if p == db_path().resolve():
        raise SandboxIsolationError("沙箱库与正式库不能是同一个文件")
    try:
        marker = json.loads(marker_path().read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SandboxIsolationError("沙箱标记缺失或无法读取，拒绝服务，不会改用正式库") from e
    if not isinstance(marker, dict) or marker.get("kind") != "practice-sandbox":
        raise SandboxIsolationError("沙箱标记无效，拒绝服务，不会改用正式库")
    if marker.get("db_file") != p.name:
        raise SandboxIsolationError("沙箱标记与数据库文件名不一致，拒绝服务")
    return p


def connect():
    conn = db.connect(check())
    db.migrate(conn)
    return conn


def reject_person_id(pid: str) -> None:
    if not isinstance(pid, str) or not PERSON_ID.fullmatch(pid):
        raise SandboxIsolationError("练习沙箱只接受 prac- 开头的虚构编号，拒绝真实档案编号")


def ensure_practitioner(conn, account: dict) -> None:
    """练习留痕需要 account 外键：只同步身份占位（id/用户名/角色），
    密码哈希为无效占位符——沙箱库永远不能用来登录，凭证不过界。"""
    from core.audit import now
    conn.execute(
        "INSERT OR IGNORE INTO account (id, username, password_hash, role, display_name, created_by, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (account["id"], account["username"], "!sandbox-no-login!", account["role"],
         account["display_name"], "sandbox-sync", now(), now()))
