"""错误提示必须说人话。

护理员/管理员看不到 JSON Schema：422 要说清"哪个字段、错在哪"，
401 要说"用户名或密码不正确"，而不是 "请求失败 422" 或英文栈。
"""
from __future__ import annotations


def test_422_says_which_field_in_chinese(seeded, login):
    login(seeded, "admin")
    r = seeded.post("/api/persons", json={"name": "x" * 80})
    assert r.status_code == 422
    body = r.json()
    assert "error" in body and "detail" not in body
    assert "姓名" in body["error"] and "太长" in body["error"]
    assert body["fields"] == ["name"]


def test_422_wrong_type_names_the_field(seeded, login):
    login(seeded, "admin")
    r = seeded.post("/api/persons", json={"name": "测试档案", "birth_year": "abc"})
    assert r.status_code == 422
    assert "出生年份" in r.json()["error"]
    assert "数字" in r.json()["error"]


def test_login_error_reads_like_a_sentence(seeded, login):
    r = login(seeded, "admin", "wrong-password")
    assert r.status_code == 401
    assert r.json()["error"] == "用户名或密码不正确"
