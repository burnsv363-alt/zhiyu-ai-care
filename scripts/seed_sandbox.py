"""初始化练习沙箱：写隔离标记 + 迁移 + 虚构种子。幂等，可重复跑。
跑法：node scripts/py.mjs scripts/seed_sandbox.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "api"))

from core import sandbox, sandbox_seed  # noqa: E402

sandbox_seed.ensure_marker()
conn = sandbox.connect()
try:
    counts = sandbox_seed.seed(conn)
finally:
    conn.close()
print(f"[sandbox] 就绪 {sandbox.sandbox_path()}（新增 {counts}；已存在不覆盖）")
