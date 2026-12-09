"""开发种子：初始管理员 + 演示护理员 + 3 个合成档案。仅用于开发/沙箱，不是生产建号流程。

用法：node scripts/py.mjs scripts/seed_dev.py
初始密码来自环境变量 SEED_ADMIN_PASSWORD / SEED_CAREGIVER_PASSWORD；
缺省用开发专用弱口令并打印警告——生产必须走管理端建号并立即改密。
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from core import db  # noqa: E402
from core.audit import audit, new_id, now  # noqa: E402
from core.security import hash_password  # noqa: E402

DEV_PASSWORD = "zhiyu-dev-2026"


def ensure_account(conn, username: str, display_name: str, role: str, password: str) -> bool:
    if conn.execute("SELECT 1 FROM account WHERE username = ?", (username,)).fetchone():
        return False
    aid = new_id("a")
    conn.execute(
        "INSERT INTO account (id, username, password_hash, role, display_name, created_by, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (aid, username, hash_password(password), role, display_name, "seed", now(), now()))
    audit(conn, "seed", "system", "account_create", f"account/{aid}", None, f"{username} / {role}")
    return True


def ensure_person(conn, pid: str, name: str, preferred: str, bed: str, profile: dict | None = None) -> bool:
    profile = profile or {}
    existing = conn.execute("SELECT * FROM person WHERE id = ?", (pid,)).fetchone()
    if existing is not None:
        # UX2：早期建的人早于档案迁移，背景字段全空 → 只回填仍为空的字段，不覆盖人已填的内容。
        fills = {k: v for k, v in profile.items()
                 if existing[k] is None
                 or (isinstance(existing[k], str) and not existing[k].strip())
                 or (k == "history_tags" and existing[k] in ("[]", "null"))}
        if fills:
            sets = ", ".join(f"{k} = ?" for k in fills)
            conn.execute(f"UPDATE person SET {sets}, updated_at = ? WHERE id = ?",
                         (*fills.values(), now(), pid))
            audit(conn, "seed", "system", "person_update", f"person/{pid}",
                  None, f"回填空背景字段：{','.join(fills)}")
        return False
    cols = ("id", "name", "preferred_name", "bed_no") + tuple(profile) + ("created_by", "created_at", "updated_at")
    vals = (pid, name, preferred, bed) + tuple(profile.values()) + ("seed", now(), now())
    conn.execute(f"INSERT INTO person ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
    audit(conn, "seed", "system", "person_create", f"person/{pid}", None, name)
    return True


def main() -> int:
    conn = db.connect()
    try:
        db.migrate(conn)
        admin_pw = os.environ.get("SEED_ADMIN_PASSWORD", DEV_PASSWORD)
        caregiver_pw = os.environ.get("SEED_CAREGIVER_PASSWORD", DEV_PASSWORD)
        created = []
        if ensure_account(conn, "admin", "管理员", "admin", admin_pw):
            created.append("admin")
        if ensure_account(conn, "huli", "刘护理", "caregiver", caregiver_pw):
            created.append("huli")
        for pid, name, preferred, bed, profile in [
            ("p-wang", "王阿姨", "王阿姨", "307",
             {"gender": "女", "birth_year": 1946, "care_level": "二级照护", "mobility": "助行器慢行",
              "diet_texture": "软食", "allergies": "青霉素过敏", "communication": "耳背靠右大声、河南话",
              "emergency_name": "王女士", "emergency_phone": "13800000001", "admitted_on": "2025-03-12",
              "history_tags": '["高血压", "骨质疏松"]', "dysphagia": "轻度", "diet_taboo": "不吃辣"}),
            ("p-zhang", "张阿姨", "张老师", "305",
             {"gender": "女", "birth_year": 1950, "care_level": "一级照护", "mobility": "自理",
              "diet_texture": "普食", "communication": "喜欢聊以前教书的事",
              "emergency_name": "张先生", "emergency_phone": "13800000002", "admitted_on": "2025-06-01",
              "history_tags": '["高血压", "糖尿病"]', "dysphagia": "无", "diet_taboo": "控糖"}),
            ("p-li", "李叔", "李师傅", "302",
             {"gender": "男", "birth_year": 1943, "care_level": "三级照护", "mobility": "轮椅协助转移",
              "diet_texture": "糊状", "allergies": "海鲜过敏", "communication": "听力弱、写字板沟通",
              "emergency_name": "李先生", "emergency_phone": "13800000003", "admitted_on": "2024-11-20",
              "history_tags": '["高血压", "脑卒中后遗症"]', "dysphagia": "中度", "diet_taboo": "忌海鲜"}),
        ]:
            if ensure_person(conn, pid, name, preferred, bed, profile):
                created.append(pid)
        conn.commit()
        print("seed ok:", ", ".join(created) if created else "（已存在，未重复创建）")
        if not os.environ.get("SEED_ADMIN_PASSWORD"):
            print("警告：admin 使用开发缺省口令，仅限本机开发；生产请走管理端建号并立即改密。")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())