"""SQLite 连接与迁移。唯一 DDL 来源 packages/shared/src/schema.sql；迁移只增不改。"""
import sqlite3
from datetime import datetime
from pathlib import Path

from core.config import ROOT, db_path

DDL = ROOT / "packages" / "shared" / "src" / "schema.sql"
MIGRATIONS = ROOT / "packages" / "shared" / "src" / "migrations"
BASELINE = "0001_baseline"


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = path or db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _applied(conn: sqlite3.Connection) -> set[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        "version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    return {r["version"] for r in conn.execute("SELECT version FROM schema_version")}


def _stamp(conn: sqlite3.Connection, version: str) -> None:
    conn.execute("INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                 (version, datetime.now().astimezone().isoformat(timespec="seconds")))


def migrate(conn: sqlite3.Connection) -> list[str]:
    done = _applied(conn)
    fresh: list[str] = []
    conn.executescript(DDL.read_text(encoding="utf-8"))
    if BASELINE not in done:
        _stamp(conn, BASELINE)
        fresh.append(BASELINE)
    if MIGRATIONS.exists():
        for sql in sorted(MIGRATIONS.glob("*.sql")):
            version = sql.stem
            if version in done:
                continue
            conn.executescript(sql.read_text(encoding="utf-8"))
            _stamp(conn, version)
            fresh.append(version)
    conn.commit()
    return fresh