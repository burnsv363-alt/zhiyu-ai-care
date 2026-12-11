"""运行配置：全部来自进程环境，.env 由启动脚本注入（不在代码里偷偷加载）。"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def db_path() -> Path:
    raw = os.environ.get("DB_URL", "").strip()
    if raw.startswith("sqlite:///"):
        target = raw[len("sqlite:///"):]
        if target == ":memory:":
            return Path(target)
        p = Path(target)
        return p if p.is_absolute() else (ROOT / p)
    return ROOT / "data" / "zhiyu.db"


def web_origins() -> list[str]:
    raw = os.environ.get("WEB_ORIGIN", "http://127.0.0.1:3000")
    return [o.strip() for o in raw.split(",") if o.strip()]