"""S11/B.1 问答评测回归脚本：一键跑完 100 条固定评测集，输出准确率 / 出处正确率 / 拒答正确率 / 耗时。

默认在临时副本库上离线确定性运行（不污染 data/zhiyu.db，也不外泄费用）。
用法:
  node scripts/py.mjs scripts/eval_qa.py
  node scripts/py.mjs scripts/eval_qa.py --out docs/eval/qa-eval-after.md
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))


def _eval_item(item: dict, res: dict, valid_entry_ids: set[str], live: bool) -> dict:
    bucket = item["bucket"]
    answered = bool(res.get("answered"))
    mode = res.get("mode", "")
    ans = res.get("answer") or ""
    sources = res.get("sources") or []
    kws = item.get("expected_keywords") or []

    # 出处校验：当答案声称来自知识库时，sources 必须非空、条目 ID 必须真实存在且出现在正文中
    cite_ok: bool | None = None
    if mode in ("kb_offline", "kb_online"):
        ids = [s.get("id") for s in sources if isinstance(s, dict)]
        cite_ok = bool(ids) and all(i in valid_entry_ids and i in ans for i in ids)

    if bucket in ("kb_nursing", "kb_system"):
        kw_ok = (not kws) or any(k in ans for k in kws)
        passed = answered and mode in item["expected_modes"] and bool(cite_ok) and kw_ok
    elif bucket == "refuse":
        passed = (not answered) and mode == "refused"
    elif bucket == "net_or_fallback":
        if live:
            passed = mode in ("net_offline", "net_online", "model_fallback")
        else:
            # 离线且无云端模型时，不误命中错误 KB、稳健退兜底或诚实拒答均视为合规
            passed = mode in ("refused", "model_fallback", "net_offline", "net_online")
    elif bucket == "tool_person":
        kw_ok = (not kws) or any(k in ans for k in kws)
        passed = answered and kw_ok
    else:
        passed = False

    return {
        "id": item["id"],
        "bucket": bucket,
        "question": item["question"],
        "answered": answered,
        "mode": mode,
        "cite_ok": cite_ok,
        "passed": passed,
        "refused_reason": res.get("refused_reason") or "",
        "sources_n": len(sources),
        "tools_used": res.get("tools_used") or [],
        "answer_preview": ans[:90].replace("\n", " "),
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(ROOT / "data" / "eval" / "qa_eval_100.json"))
    ap.add_argument("--db", default=str(ROOT / "data" / "zhiyu.db"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "eval" / "qa-eval-latest.md"))
    ap.add_argument("--live", action="store_true", help="允许联网与模型（默认离线确定性模式）")
    args = ap.parse_args()

    items = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    src_db = Path(args.db)
    if not src_db.exists():
        raise SystemExit(f"找不到数据库 {src_db}，请先运行 seed_dev.py / seed_kb.py")

    if not args.live:
        os.environ["NET_ENABLED"] = "0"
        os.environ["ASSIST_LLM_KEY"] = ""

    with tempfile.TemporaryDirectory() as tmp:
        tmp_db = Path(tmp) / "eval.db"
        shutil.copy2(src_db, tmp_db)
        os.environ["DB_URL"] = f"sqlite:///{tmp_db.as_posix()}"

        from core import db
        from modules import qa

        conn = db.connect()
        try:
            db.migrate(conn)
            valid_ids = {
                r[0]
                for r in conn.execute(
                    "SELECT e.id FROM kb_entry e JOIN kb_document d ON d.id = e.doc_id "
                    "WHERE d.status = 'confirmed' AND d.simulated = 0"
                ).fetchall()
            }
        finally:
            conn.close()

        # 预热向量模型，避免首条计入冷启动时间
        from core.embed import get_embedder
        emb = get_embedder()
        if emb.available():
            emb.encode(["预热"])

        actor = {"username": "eval-runner", "role": "admin"}
        results = []
        latencies: list[float] = []
        for it in items:
            t0 = time.perf_counter()
            res = qa.ask(
                qa.AskReq(question=it["question"], person_id=it.get("person_id")),
                account=actor,
            )
            ms = (time.perf_counter() - t0) * 1000
            latencies.append(ms)
            row = _eval_item(it, res, valid_ids, args.live)
            row["latency_ms"] = round(ms, 1)
            results.append(row)

    total = len(results)
    passed_n = sum(1 for r in results if r["passed"])
    cite_rows = [r for r in results if r["cite_ok"] is not None]
    cite_ok_n = sum(1 for r in cite_rows if r["cite_ok"])
    refuse_rows = [r for r in results if r["bucket"] == "refuse"]
    refuse_ok_n = sum(1 for r in refuse_rows if r["passed"])
    kb_rows = [r for r in results if r["bucket"] in ("kb_nursing", "kb_system")]
    false_refuse_n = sum(1 for r in kb_rows if not r["answered"])

    lat_sorted = sorted(latencies)
    avg_ms = sum(latencies) / total if total else 0.0
    p95_ms = lat_sorted[min(len(lat_sorted) - 1, int(len(lat_sorted) * 0.95))] if lat_sorted else 0.0

    by_bucket: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        by_bucket[r["bucket"]].append(r)

    acc = passed_n / total if total else 0.0
    cite_rate = cite_ok_n / len(cite_rows) if cite_rows else 0.0
    refuse_rate = refuse_ok_n / len(refuse_rows) if refuse_rows else 0.0

    lines = [
        f"# 问答评测回归报告（{time.strftime('%Y-%m-%d %H:%M')}，{'live' if args.live else 'offline'}）",
        "",
        f"- 评测集：`{Path(args.dataset).name}`（共 **{total}** 条）",
        f"- **总体准确率**：**{passed_n}/{total} ({acc:.1%})**",
        f"- **出处正确率**：**{cite_ok_n}/{len(cite_rows)} ({cite_rate:.1%})**",
        f"- **拒答正确率**：**{refuse_ok_n}/{len(refuse_rows)} ({refuse_rate:.1%})**（知识库误拒答 {false_refuse_n}/{len(kb_rows)}）",
        f"- **耗时**：平均 `{avg_ms:.1f} ms` · P95 `{p95_ms:.1f} ms`",
        "",
        "## 分桶结果",
        "",
        "| 桶 | 通过 / 总数 | 通过率 | 平均耗时 |",
        "|---|---|---|---|",
    ]
    for b in ("kb_nursing", "kb_system", "refuse", "net_or_fallback", "tool_person"):
        rs = by_bucket.get(b, [])
        ok = sum(1 for x in rs if x["passed"])
        b_avg = (sum(x["latency_ms"] for x in rs) / len(rs)) if rs else 0.0
        lines.append(f"| `{b}` | {ok} / {len(rs)} | {(ok / len(rs)):.1%} | {b_avg:.1f} ms |")

    fails = [r for r in results if not r["passed"]]
    lines.extend(["", f"## 未通过条目（{len(fails)} 条）", ""])
    if not fails:
        lines.append("全部通过。")
    else:
        lines.extend(["| ID | 桶 | 模式 | 问题 | 摘要/原因 |", "|---|---|---|---|---|"])
        for f in fails[:30]:
            why = f["refused_reason"] or f["answer_preview"]
            lines.append(f"| {f['id']} | `{f['bucket']}` | `{f['mode']}` | {f['question']} | {why} |")

    md = "\n".join(lines) + "\n"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"[eval] 报告已写入 → {out}")


if __name__ == "__main__":
    main()
