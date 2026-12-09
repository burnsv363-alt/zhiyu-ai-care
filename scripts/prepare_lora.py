"""S10 老人 LoRA 准备：go/no-go 门槛打印 + 数据集校验 + runbook 生成。**不执行训练**。
训练执行 = 门槛齐备后的外部步骤（按 runbook）；torch/funasr 缺失或数据未达 M=200 → exit 1 明确拒跑。
基座 = SenseVoiceSmall（用户拍板 2026-11-23）；产物经同卷横评闸后才可切换产品引擎目录。

用法:
  node scripts/py.mjs scripts/prepare_lora.py
  node scripts/py.mjs scripts/prepare_lora.py --data temp/.../dataset_elder.jsonl --out temp/lora-runbook.md
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))
sys.path.insert(0, str(ROOT / "scripts"))

from prepare_ft_data import ELDER_M  # noqa: E402


def _importable(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:  # noqa: BLE001
        return False


def gates(data: Path) -> dict:
    rows = []
    if data.exists():
        rows = [json.loads(l) for l in data.read_text(encoding="utf-8").splitlines() if l.strip()]
    sv = ROOT / "models" / "sherpa" / "sensevoice" / "model.int8.onnx"
    return {
        "torch 可用": _importable("torch"),
        "funasr 可用（SenseVoice LoRA 训练链）": _importable("funasr"),
        "peft 可用": _importable("peft"),
        f"老人复核数据集 ≥{ELDER_M} 条": len(rows) >= ELDER_M,
        "数据集每条含 audio+sentence": all(r.get("audio") and r.get("sentence") for r in rows) if rows else False,
        "SenseVoice 基座权重在位": sv.exists(),
        "伦理/同意链登记册存在": (ROOT / "data" / "training" / "manifest.jsonl").exists(),
    }


RUNBOOK = """# 老人河南话 LoRA 一轮 · 执行 runbook（{date}）

> 状态：{status}。本 runbook 由 scripts/prepare_lora.py 生成；**门槛未齐禁止执行训练**。
> 基座：SenseVoiceSmall（主基座，用户拍板 2026-11-23）；whisper 离线兜底不动。
> 数据集：{data}（{n} 条；M={m} 双人复核+consent+伦理齐备）。

## 0. 门槛复核（每次执行前重跑 prepare_lora.py）
- torch / funasr / peft 可导入；数据集 ≥M；基座权重在位。任一 ✗ → 停止。

## 1. 环境安装（本机 PyPI 被 MITM 拦的既定路线）
- curl 从阿里云镜像下 wheel + sha256 校验 + `uv pip install --no-deps` 本地装（见记忆 env-windows-dev-toolchain）；
  torch CPU/cu12 轮子体积大，先确认磁盘与下载源可达；funasr 依赖链按同法补齐。
- 装完重跑 prepare_lora.py 确认 ✓。

## 2. LoRA 配置定稿（**待环境就绪后按所装 funasr 版本文档核验，当前为草案占位**）
- 模型：iic/SenseVoiceSmall（hf-mirror 可达）；LoRA 注入 attention q/v（rank 8–16 起步）。
- 数据：dataset_elder.jsonl（audio+sentence）；按 funasr SenseVoice 微调数据格式转换（jsonl→scp/wav.scp 或 datasets 格式，依版本）。
- 超参草案：lr 1e-4、epoch 3–5、batch 16、warmup 0.1；**以同卷闸结果为准迭代，不凭感觉调**。
- 灾难性遗忘对照：普通话分片（sapi-synth）CER 劣化 ≤ +0.02。

## 3. 训练与导出
- funasr 微调入口执行 LoRA 训练（命令依所装版本文档定稿后补录于此）。
- 合并 LoRA → 导出 ONNX（SenseVoice 仓库 export-onnx.py 路线）→ int8 量化 → `models/ft-sv-henan/`（gitignore）。

## 4. 同卷闸（硬闸，不过不上线）
- `SHERPA_MODEL_DIR=models/ft-sv-henan` 跑 `scripts/cross_eval.py --adapters sensevoice`（同 manifest 同闸）：
  危险词召回 100%；老人分片 CER 改善；普通话分片 CER 劣化 ≤ +0.02；p95 报告。
- 基线对照：docs/training/cross-eval-20261123.md（SenseVoice CER 0.036 / p95 219ms）。

## 5. 产品切换与回滚
- 切换：dev/生产 env `SHERPA_MODEL_DIR=models/ft-sv-henan`（VOICE_ENGINE 仍 sensevoice）；重启 voice（不热重载）。
- 回滚：unset SHERPA_MODEL_DIR 重启即回基座；whisper 兜底链路不变。
- 月级节奏：每月最多一轮；每轮只收已确认高质量数据；本轮记录落 docs/training/finetune-log-<date>.md。

## 6. 红线复核
- 召回闸 100% 不因微调放宽；模拟音频不进训练集；撤回录音永不训练；置信度契约不变（sherpa 不暴露→人核）。
"""


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "training" / "ft" / "dataset_elder.jsonl"))
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    data = Path(a.data)
    g = gates(data)
    n = len([l for l in data.read_text(encoding="utf-8").splitlines() if l.strip()]) if data.exists() else 0
    ok = all(g.values())
    for k, v in g.items():
        print(f"[lora-prep] {'✓' if v else '✗'} {k}")
    print(f"[lora-prep] 数据集 {n} 条（M={ELDER_M}）；状态={'READY（仍不自动训练，按 runbook 人工执行）' if ok else 'BLOCKED（门槛未齐，拒跑）'}")
    md = RUNBOOK.format(date=time.strftime("%Y-%m-%d %H:%M"),
                        status="READY" if ok else "BLOCKED", data=data, n=n, m=ELDER_M)
    out = Path(a.out) if a.out else ROOT / "docs" / "training" / f"lora-runbook-{time.strftime('%Y%m%d')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(f"[lora-prep] runbook → {out}")
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
