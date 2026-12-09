"""S1 测试夹具：临时库 + 种子账号。不碰开发库。"""
import os
import sys
from pathlib import Path

import pytest

# 单测默认 whisper 引擎（置信度逻辑用例依赖 FakeModel 注入 _m）；
# sherpa 基座由引擎切换专项用例与 scripts/cross_eval.py 横评覆盖。
os.environ.setdefault("VOICE_ENGINE", "whisper")
# 单测不加载真 embedding 权重（确定性+免模型依赖）：意图混合检索退 bigram，
# 混合路径由假 embedder 专项用例与 e2e/真模型冒烟覆盖。
os.environ.setdefault("EMBED_MODEL_DIR", str(Path(__file__).resolve().parents[1] / "temp" / "no-embed-model"))
# 测试栈允许模拟/虚构输入（正式库默认拒收，见 ALLOW_SIMULATED_INPUT 闸）
os.environ.setdefault("ALLOW_SIMULATED_INPUT", "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

PASSWORD = "test-pass-123"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_URL", "sqlite:///" + (tmp_path / "t.db").as_posix())
    from fastapi.testclient import TestClient
    import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture()
def seeded(client):
    from core import db
    from core.audit import new_id, now
    from core.security import hash_password
    conn = db.connect()
    for username, role, display in [("admin", "admin", "管理员"), ("huli", "caregiver", "刘护理")]:
        conn.execute(
            "INSERT INTO account (id, username, password_hash, role, display_name, created_by, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (new_id("a"), username, hash_password(PASSWORD), role, display, "test", now(), now()))
    conn.commit()
    conn.close()
    return client


@pytest.fixture()
def login():
    def _login(client, username, password=PASSWORD):
        return client.post("/api/auth/login", json={"username": username, "password": password})
    return _login


@pytest.fixture()
def person_id(seeded):
    from core import db
    from core.audit import new_id, now
    conn = db.connect()
    pid = new_id("p")
    conn.execute(
        "INSERT INTO person (id, name, preferred_name, bed_no, created_by, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (pid, "测试老人", "测试老人", "901", "test", now(), now()))
    conn.commit()
    conn.close()
    return pid


def make_tip(client, login, person_id, content, conditions="本人清醒且愿意互动时",
             exclusions="本人拒绝或更不安时停止", status="confirmed"):
    """建提示并按需复核到 confirmed。返回 tip dict。"""
    login(client, "admin")
    r = client.post("/api/tips", json={"person_id": person_id, "content": content,
                                       "source": "护理员观察", "conditions": conditions,
                                       "exclusions": exclusions})
    assert r.status_code == 200, r.text
    tip = r.json()["tip"]
    if status == "confirmed":
        r = client.post(f"/api/tips/{tip['tip_id']}/review",
                        json={"status": "confirmed", "reviewed": True,
                              "source_updated_at": tip["updated_at"],
                              "conditions": conditions, "exclusions": exclusions})
        assert r.status_code == 200, r.text
        tip["status"] = "confirmed"
        listing = client.get(f"/api/persons/{person_id}/tips").json()["items"]
        tip["updated_at"] = next(t["updated_at"] for t in listing if t["tip_id"] == tip["tip_id"])
    return tip