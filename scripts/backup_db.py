"""备份 data/*.db（含沙箱库）：sqlite 在线备份 + 完整性检查 + 计数快照。

用法：python scripts/backup_db.py [--out snapshots]
恢复：停栈后把快照文件覆盖回 data/ 对应文件名即可；恢复后跑一遍完整性检查与计数对比。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_DIR = ROOT / "data"
FILES = ["zhiyu.db", "sandbox.db"]
COUNT_QUERIES = {
    "zhiyu.db": ["person", "account", "elder_case", "event", "intent_session", "case_feedback", "kb_document", "kb_entry", "audit"],
    "sandbox.db": ["person", "elder_case", "event", "tip"],
}


def backup_one(src: Path, dst: Path) -> dict:
    con = sqlite3.connect(str(src))
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        out = sqlite3.connect(str(dst))
        try:
            con.backup(out)
            out.commit()
        finally:
            out.close()
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    chk = sqlite3.connect(str(dst))
    try:
        counts = {}
        for table in COUNT_QUERIES.get(src.name, []):
            try:
                counts[table] = chk.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            except sqlite3.Error:
                counts[table] = None
        chk_ok = chk.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        chk.close()
    return {"file": src.name, "integrity": ok, "restored_integrity": chk_ok, "counts": counts}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "snapshots"))
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    report = []
    for name in FILES:
        src = DB_DIR / name
        if not src.exists():
            print("跳过（不存在）:", name)
            continue
        dst = out_dir / f"{stamp}-{name}"
        report.append(backup_one(src, dst))
        print("已备份:", dst, report[-1]["counts"])
    (out_dir / f"{stamp}-manifest.json").write_text(
        json.dumps({"at": stamp, "items": report}, ensure_ascii=False, indent=2), encoding="utf-8")
    bad = [r for r in report if r["integrity"] != "ok" or r["restored_integrity"] != "ok"]
    if bad:
        print("完整性检查失败:", bad)
        return 1
    print("备份完成，完整性 ok。")
    return 0


if __name__ == "__main__":
    sys.exit(main())