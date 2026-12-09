# 语音交互形态与本机方言 ASR 自训说明

> 更新日期：2026-12-04 ｜ 记录智语 v2 已落地的本机语音链路、河南方言微调成果，以及后续语音交互演进规划。

---

## 一、已落地的语音架构（本机推理 · 音频不出院不落盘）

1. **前端采集（`apps/web/lib/voice.ts` + `components/mobile/MicButton.tsx`）**
   - 16 kHz 单声道 PCM16 内存采集（优先 `AudioWorklet`，失败自动降级 `ScriptProcessorNode`），单次上限 60 秒；音频识别后即刻丢弃，绝不落盘不上云。
   - **交互打磨**：按住说话时提供实时 5 柱声波动画、雷达扩散脉冲光晕与计时提示；支持**手指上滑松手取消录音**；针对权限拒绝、非 HTTPS 上下文、设备被占用给出精确中文排查指引。
2. **授权双闸（`services/api/modules/voice.py`）**
   - 护理员口述走 `/api/voice/transcribe`；老人原话走 `/api/voice/elder-transcribe`，前置「按人语音授权 + 伦理审查通过」双闸，未授权返回 403 且前端自动降级为「护理员代述」。
3. **本机推理与后处理（`services/voice/`）**
   - **主推荐引擎**：微调版 **`SenseVoiceSmall` int8 ONNX**（`models/sherpa-ft/sensevoice/model.int8.onnx`，239.4 MB），原版保留于 `models/sherpa/sensevoice/` 支持通过 `.env` 一键无损回滚。
   - **兜底引擎**：`faster-whisper small`（支持 RTX 4060 CUDA 加速或 CPU 运行），提供真实逐字置信度与低置信拒猜拦截。
   - **前置 VAD 与后处理**：`vad.py` 过滤静音与有效语音占比硬闸；`asr/glossary.py` 执行护理专业词表硬纠错（明确跳过危险词，防止误改高危表达）。
4. **人工核对 + AI 方言谐音顺句（`core/voice_polish.py`）**
   - 松手转写后必须经「核对转写」弹窗人工确认；可选点击「AI 方言顺句建议」（`POST /api/voice/polish`），**仅发送脱敏短文本、不传音频、不覆盖原文**，且内建**危险词防丢失硬拦截**，须护理员主动点采纳。

---

## 二、本机方言 ASR 微调落地成果（2026-12-04 实测）

围绕「河南方言 + 养老护理高危词 + 普通话防遗忘」完成了本机 RTX 4060 GPU 微调闭环（训练脚本 `scripts/train_sensevoice.py` 与 `scripts/train_lora.py`）：

- **微调策略**：冻结 `SenseVoiceSmall` 底层声学编码器（`embed` + `encoders0` + 49 层 `encoders`），仅解冻顶部 10 层 `tp_encoders` + `tp_norm` + `ctc`（可训练参数 `44.4M / 234.0M`，占比 `19.0%`）；在 296 条混合语料（78 条自采真人河南话 ×2 + 10 条模拟护理句 + 10 条护理基准句 + 120 条 THCHS-30 普通话防遗忘样本）上训练 5 epochs（耗时 342.6s），导出 int8 ONNX。
- **三项独立测试集对比**：

| 引擎 | 14 条独立河南话测试集 CER | 10 条护理高危词集 CER / 召回 | 20 条 THCHS-30 普通话 CER | 中位耗时 |
|---|---:|---:|---:|---:|
| `whisper-small` 原版 | `0.892` | `0.044` / `100%` | — | — |
| `whisper-small` LoRA | `0.739` | `0.018` / `100%` | — | `800 ms` (GPU) |
| `SenseVoice` 原版 ONNX | `0.561` | `0.018` / `100%` | `0.075` | `508 ms` (CPU) |
| **`SenseVoice-FT` ONNX** | **`0.552`** | **`0.000` / `100%`** | **`0.075`（零退化）** | **`513 ms` (CPU)** |

> 完整实验报告见 [eval-sensevoice-before-after.md](training/eval-sensevoice-before-after.md) 与 [eval-henan-gpu-v2.md](training/eval-henan-gpu-v2.md)；真实语料来源边界见 [真实性声明.md](真实性声明.md)。

### 模型切换与一键回滚
- **启用微调版**：`.env` 设置 `VOICE_ENGINE=sensevoice` 与 `SHERPA_MODEL_DIR=D:\黑客松\models\sherpa-ft`，重启语音服务。
- **无损回滚原版**：删除或注释 `.env` 中的 `SHERPA_MODEL_DIR` 行并重启。

---

## 三、语音交互三形态演进规划

| 形态 | 交互体验 | 当前状态 | 关键技术说明 |
|---|---|---|---|
| **形态 A：按住说话 → 核对发送** | 与微信一致，带 5 柱声波、上滑取消、AI 顺句、L1/L2 回复与 TTS 朗读 | **已完整落地** | 兼顾零学习成本、人在环核对与高危拦截 |
| **形态 B：床旁免提语音通话（半双工自动轮转）** | 点一下「通话」进入免提：250ms 首字预缓冲 + 1.25s 静音自动断句 → 本机转写 → 播报自动续听 + 一键打断 + 挂断自动生成可核对记录草稿 | **已完整落地**（`VoiceCallOverlay` + `ContinuousVoiceListener`） | 主动开启、挂断即释麦（不持续监听）；真正解放护理员双手并减少事后写记录负担 |
| **形态 C：流式边说边出字 / 全双工通话** | 说话过程中实时落字或双方同时发声（需硬件/WebRTC 回声消除 AEC） | 远期演进项 | 需结合养老院真实降噪设备进一步验证 AEC 与老人慢语速断句 |
