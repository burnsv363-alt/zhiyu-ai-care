# 微调计划 v2.1 · 河南方言 + 养老护理 ASR 轻量微调与合规门槛

> 更新日期：2026-12-04  
> 本文件同时服务 `scripts/prepare_ft_data.py` 与 `scripts/prepare_lora.py` 门槛门禁：  
> 1）**演示与技术验证阶段**已完成本机 RTX 4060 GPU 微调闭环与无损回滚上线（见 §1）；  
> 2）**进入真实养老机构采集老人原声微调前**，仍严格执行 `M=200` 复核 + 授权 + 伦理审查硬门槛（见 §2–§4）。

---

## 1. 演示阶段微调落地进展（2026-12-04 已完成）

在合规边界内使用团队自采河南方言真人语料（78 条训练 / 14 条独立测试）+ 公开普通话数据集 THCHS-30（120 条正则 / 20 条未见测试）+ 少量显式标注模拟的护理高危短句，已打通从 PyTorch 训练到 ONNX int8 导出的完整本地管线（`scripts/train_sensevoice.py`、`scripts/train_lora.py`）：

- **主产物**：`models/sherpa-ft/sensevoice/model.int8.onnx`（239.4 MB，冻结 49 层底层编码器，仅微调顶部 10 层 `tp_encoders + tp_norm + ctc`），保留 `models/sherpa/sensevoice/` 一键无损回滚。
- **对照实验**：`models/whisper-small-lora-int8/`（Whisper LoRA，RTX 4060 p50 800 ms，14 条河南话 CER `0.892 → 0.739`）。
- **三项独立验收结果**（详见 [eval-sensevoice-before-after.md](eval-sensevoice-before-after.md)）：
  - 14 条独立真实河南话测试集：`CER 0.561 → 0.552`（中位 `513 ms`，较 `whisper-small` 基线 `0.892` 下降 `0.340`）
  - 10 条护理高危词基准集：**`CER 0.000`**，危险词召回 **`100%`** 硬闸通过
  - 20 条独立 THCHS-30 普通话测试集：**`CER 0.075 → 0.075`**（普通话零退化）

---

## 2. 真实机构上线微调硬门槛（Go / No-Go）

进入真实养老机构采集在院老人语音做新一轮适配时，**门槛未齐不启动训练**，每轮必须过同卷硬闸才允许上线：

| 门槛项 | 要求 | 当前状态（2026-12-04） |
|---|---|---|
| 本机 GPU 训练与 ONNX 导出环境 | PyTorch + FunASR / PEFT + CUDA 可复现 | **✓ 已打通**（RTX 4060 实测完成） |
| 危险词召回硬闸 | 同卷评测危险词召回 **100%** | **✓ 已通过**（`CER 0.000 / 100%`） |
| 普通话防遗忘检查 | 普通话未见分片 CER 劣化 `≤ +0.02` | **✓ 已通过**（`0.075 → 0.075`，劣化 `0.000`） |
| 置信度与人核契约 | `SenseVoice` 诚实标注 `confidence_available=false` + VAD 占比闸 + 逐字人核 | **✓ 已落地** |
| 真实在院老人复核录音 `M ≥ 200` | 双人复核（`provisional=False`）+ 已签同意 + 未撤回 + 绑定伦理审查 ID | **待机构试点后采集**（演示期严禁混入未授权老人真实录音） |
| 机构试点一周真实交互 `N ≥ 30` | `scripts/usage_report.py` 判定 | **待机构试点启动** |

---

## 3. 真实采集与数据治理约束

- `scripts/collect_audio.py --shard elder-real --ethics-review-id …` 执行硬闸登记；模拟音频严禁进入 `elder-real`。
- `scripts/prepare_ft_data.py` 自动排除未签同意、已撤回、单人初标（`provisional=True`）及模拟分片，输出 `data/training/ft/dataset_elder.jsonl`。
- 公开第三方语料在许可证核验通过前严禁直接商用混入。
- 配套规范：[annotation-spec.md](annotation-spec.md)（逐字标注规范）与 [consent-form.md](consent-form.md)（录音知情同意书模板）。

---

## 4. 低频迭代节奏与回滚纪律

- **知识库优先、模型低频微调**：日常优化以老人独立案例库与护理词表增量更新为主；ASR 模型最多**月级**微调一轮，不因单次交互触发训练。
- **同卷过闸才上线**：任一指标（危险词召回 100%、普通话防遗忘、目标方言改善、延迟不劣化超 2×）未达标即放弃上线，保留上一版本 `models/sherpa/` 与 `models/sherpa-ft/` 无损回滚能力。
