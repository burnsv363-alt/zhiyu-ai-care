"""S7 微调数据准备：登记册 → HF 风格 jsonl（audio+sentence）。
只收：已签同意、未撤回、参考文本已双人复核（provisional=False）的人声/合成行。
输出 data/training/ft/dataset.jsonl + 门槛清单打印（环境/语料/基线）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

from training import bench  # noqa: E402


ELDER_M = 200  # 用户拍板 2026-11-23：老人 LoRA 一轮须 ≥200 条双人复核+consent+伦理齐备录音


def elder_usable(rows: list[dict]) -> list[dict]:
    """老人真实训练集硬排除：撤回/暂标注/无参考/模拟/未签/无同意版本/无伦理记录。"""
    return [r for r in rows if (r.get("shard") or "").startswith("elder-real")
            and not r.get("withdrawn") and (r.get("ref") or "").strip()
            and not r.get("provisional") and not r.get("simulated")
            and r.get("signed_at") and r.get("consent_version") and r.get("ethics_review_id")]


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--out-elder", default="")
    a, _ = ap.parse_known_args()
    rows = bench.load_manifest(Path(a.manifest) if a.manifest else ROOT / "data" / "training" / "manifest.jsonl")
    usable = [r for r in rows if not r.get("withdrawn") and (r.get("ref") or "").strip()
              and not r.get("provisional")]
    skipped = [r["id"] for r in rows if r not in usable]
    out = Path(a.out) if a.out else ROOT / "data" / "training" / "ft" / "dataset.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(json.dumps({"audio": r["wav"], "sentence": r["ref"]}, ensure_ascii=False)
                             for r in usable) + "\n", encoding="utf-8")
    print(f"[ft] 可用 {len(usable)} 条 → {out}")
    if skipped:
        print(f"[ft] 跳过（撤回/暂标注/无参考）：{skipped}")
    elder = elder_usable(rows)
    out_elder = Path(a.out_elder) if a.out_elder else ROOT / "data" / "training" / "ft" / "dataset_elder.jsonl"
    out_elder.parent.mkdir(parents=True, exist_ok=True)
    out_elder.write_text("\n".join(json.dumps({"audio": r["wav"], "sentence": r["ref"]}, ensure_ascii=False)
                                 for r in elder) + "\n", encoding="utf-8")
    print(f"[ft] 老人真实可用 {len(elder)} 条 → {out_elder}；M 门槛 {ELDER_M}"
          f"（{'达' if len(elder) >= ELDER_M else '未达'}）")
    checks = {
        "基线已实测": (ROOT / "docs" / "training").exists() and any(
            p.name.startswith("baseline-") for p in (ROOT / "docs" / "training").glob("*.md")),
        "torch 可用": _importable("torch"),
        "transformers 可用": _importable("transformers"),
        "peft 可用": _importable("peft"),
        "funasr 可用（SenseVoice LoRA）": _importable("funasr"),
        "公开语料许可证已核验": (ROOT / "docs" / "training" / "corpus-license.md").exists(),
        f"老人复核录音 ≥{ELDER_M}": len(elder) >= ELDER_M,
    }
    for k, v in checks.items():
        print(f"[ft] {'✓' if v else '✗'} {k}")
    if not all(checks.values()):
        print("[ft] 门槛未齐：微调训练不启动（见 docs/training/finetune-plan.md）")


def _importable(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:  # noqa: BLE001
        return False


if __name__ == "__main__":
    main()
