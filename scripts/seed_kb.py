"""S11 种子知识库入库：NursingPiles/CareQA 等 jsonl → kb_document(seed)+kb_entry(draft)。
许可证核验闸 fail-closed：docs/training/kb-license.md 不存在或未标「核验通过」→ exit 1 拒入库。
入库仍为 draft：人审确认后才可检索（与上传同闸）。向量本地算，不出院。

用法:
  node scripts/py.mjs scripts/seed_kb.py --file corpus.jsonl --title NursingPiles河南护理子集
jsonl 行格式: {"title": "...", "content": "..."}（content 为一条知识/问答对原文）
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from core.embed import get_embedder, to_blob  # noqa: E402
from core.audit import new_id, now  # noqa: E402
from modules.qa import classify_domain  # noqa: E402

LICENSE = ROOT / "docs" / "training" / "kb-license.md"


def license_verified() -> bool:
    return LICENSE.exists() and "核验通过" in LICENSE.read_text(encoding="utf-8")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--db", default=str(ROOT / "data" / "zhiyu.db"))
    ap.add_argument("--license-note", default="")
    a = ap.parse_args()
    if not license_verified():
        print("[seed-kb] 许可证核验闸未通过（缺 docs/training/kb-license.md 或未标「核验通过」）：拒入库")
        raise SystemExit(1)
    if not get_embedder().available():
        print("[seed-kb] 向量服务不可用（缺 embedding 权重）：拒入库")
        raise SystemExit(1)
    rows = [json.loads(l) for l in Path(a.file).read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if (r.get("content") or "").strip()]
    if not rows:
        print("[seed-kb] 无有效行")
        raise SystemExit(1)
    vecs = get_embedder().encode([r["content"] for r in rows])
    conn = sqlite3.connect(a.db)
    conn.row_factory = sqlite3.Row
    try:
        did = new_id("kd")
        conn.execute(
            "INSERT INTO kb_document (id, title, filename, format, source_type, license_note, simulated, "
            "status, chunk_n, uploaded_by, uploaded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (did, a.title, Path(a.file).name, "txt", "seed", a.license_note, 0, "draft",
             len(rows), "seed-script", now()))
        for r, v in zip(rows, vecs):
            conn.execute(
                "INSERT INTO kb_entry (id, doc_id, title, content, domain, embedding, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (new_id("ke"), did, r.get("title") or a.title, r["content"],
                 classify_domain(r["content"]), to_blob(v), now()))
        conn.commit()
        print(f"[seed-kb] {len(rows)} 条 → kb/{did}（draft 待人审）")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
