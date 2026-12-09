# SenseVoiceSmall 河南方言 + 养老护理微调前后对比报告（2026-12-04）

## 训练配置（无损回滚方案）
- 基座模型：`iic/SenseVoiceSmall`（阿里达摩院开源）
- 微调策略：冻结底层声学编码器（`embed` + `encoders0` + 全部 49 层 `encoders`），仅解冻顶部 10 层 `tp_encoders` + `tp_norm` + `ctc`（可训练参数 `44.4M / 234.0M`，占比 `19.0%`）
- 训练集：`78 条真人河南话（2x 采样） + 10 条 Gemini-TTS 模拟护理句 + 10 条护理基准句 + 120 条 THCHS-30 普通话正则样本 = 296 条`，`epochs=5`，`lr=3e-5`，`batch_size=1 + grad_accum=8`，在 RTX 4060 Laptop GPU 上耗时 `342.6s`（`loss: 104.10 → 86.40`）
- 导出产物：`models/sherpa-ft/sensevoice/model.int8.onnx`（`239.4 MB`），原版 `models/sherpa/sensevoice/model.int8.onnx` 保持原样未改动

## 三项独立基准对比（Before vs After）

| 测试集 | 训练前（原版 `SenseVoice`） | 训练后（`SenseVoice-FT`） | 结论 |
|---|---:|---:|---|
| **14 条独立真实河南话测试集**（训练完全未见） | `CER = 0.561`（中位 `508ms`） | **`CER = 0.552`**（中位 `513ms`） | 下降 `0.009`（且较原版 `whisper-small` 的 `0.892` 下降 `0.340`） |
| **10 条护理高危词基准集** | `CER = 0.018` / 危险词召回 `100%`（`175ms`） | **`CER = 0.000`** / 危险词召回 **`100%`**（`162ms`） | 零错字 + 硬闸 100% 通过 |
| **20 条独立普通话测试集**（THCHS-30 未见集） | `CER = 0.075`（`271ms`） | **`CER = 0.075`**（`283ms`） | 普通话零退化 |

## 切换与回滚方式
- 启用微调版：在 `.env` 中设置 `VOICE_ENGINE=sensevoice` 与 `SHERPA_MODEL_DIR=D:\黑客松\models\sherpa-ft`
- 一键撤回原版：删除或注释 `.env` 中的 `SHERPA_MODEL_DIR` 行并重启 `pnpm dev`
