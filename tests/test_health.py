"""S0 冒烟：/health 与启动迁移。临时库，不碰开发库。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from fastapi.testclient import TestClient  # noqa: E402


def test_health_and_migration(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_URL", "sqlite:///" + (tmp_path / "t.db").as_posix())
    import main
    with TestClient(main.app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["stage"] == "S12"
    import sqlite3
    con = sqlite3.connect(tmp_path / "t.db")
    versions = [row[0] for row in con.execute("SELECT version FROM schema_version")]
    con.close()
    assert "0001_baseline" in versions


def test_db_path_resolution(tmp_path, monkeypatch):
    from core import config

    monkeypatch.delenv("DB_URL", raising=False)
    assert config.db_path() == config.ROOT / "data" / "zhiyu.db"

    monkeypatch.setenv("DB_URL", "sqlite:///data/custom.db")
    assert config.db_path() == config.ROOT / "data" / "custom.db"

    abs_db = tmp_path / "abs.db"
    monkeypatch.setenv("DB_URL", "sqlite:///" + abs_db.as_posix())
    assert config.db_path() == abs_db

    monkeypatch.setenv("DB_URL", "sqlite:///:memory:")
    assert config.db_path() == Path(":memory:")
