"""审计：所有写操作必须落一条；actor 必填，责任链不能断。"""
import sqlite3
import uuid
from datetime import datetime


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def audit(conn: sqlite3.Connection, actor: str, role: str, action: str, target: str,
          before: str | None = None, after: str | None = None) -> None:
    if not actor:
        raise ValueError("写操作缺少 actor：谁做的必须写清楚")
    conn.execute(
        "INSERT INTO audit (id, actor, role, action, target, before, after, ts) VALUES (?,?,?,?,?,?,?,?)",
        (new_id("au"), actor, role, action, target, before, after, now()))