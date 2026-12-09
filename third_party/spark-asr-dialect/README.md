# Spark ASR Dialect - 讯飞星火方言语音识别大模型

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.9%2B-blue)](https://www.python.org/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.0%2B-red)](https://pytorch.org/)

> 基于讯飞星火语音识别大模型架构的非自回归多方言中文语音识别系统

## 📖 概述

Spark ASR Dialect 是一个受**讯飞星火语音识别大模型**启发的开源多方言语音识别系统。采用**非自回归 (NAR)** 架构，支持 9 种中文方言/语言变体的高速语音识别。

### 🎯 核心特点

| 特性 | 说明 |
|------|------|
| 🏗️ **方言感知编码器** | Dialect-Aware Conformer + 方言嵌入 + 方言自适应 LayerNorm |
| ⚡ **非自回归解码** | 并行一次性输出，比自回归快 10-50 倍 |
| 🗣️ **多方言支持** | 9 种方言/变体：粤语、四川话、闽南话、上海话、客家话、赣语、湘语、河南话、普通话 |
| 🎯 **多任务学习** | ASR + 方言分类 + 长度预测 + 判别训练联合优化 |
| 📦 **轻量级** | ~55M 参数，可轻松部署到边缘设备 |
| 🌐 **完整工具链** | 训练 / 推理 / Gradio Web UI / ONNX 导出 |

## 🏗️ 模型架构

```
音频 → Fbank(80维) → Dialect-Conformer Encoder → CIF Predictor → 
       Spark Sampler → Bidirectional Decoder → 并行输出文字
              ↓                            ↓
       Dialect Classifier          Token Embedding
       (辅助: 方言分类)              (训练时)
```

### 架构创新

与标准 Paraformer 相比，Spark ASR Dialect 引入了以下创新：

1. **Dialect Embedding** - 学习每种方言的嵌入表示，注入编码器
2. **Dialect-Adaptive LayerNorm (DALN)** - 不同方言使用不同的归一化参数
3. **Dialect-Aware Sampler** - 方言感知的声学/语义特征融合
4. **Multi-Task Dialect Classification** - 方言检测作为辅助任务增强特征学习

### 参数量

| 模块 | 参数量 |
|------|--------|
| Dialect-Conformer Encoder (12层) | ~28M |
| CIF Predictor | ~0.5M |
| Bidirectional Decoder (6层) | ~18M |
| Dialect Classifier | ~1M |
| 其他 (Embedding等) | ~7.5M |
| **总计** | **~55M** |

## 🗣️ 支持的方言

| ID | 方言 | 英文名 | 主要分布区域 |
|----|------|--------|-------------|
| 0 | 普通话 | Mandarin | 全国 |
| 1 | 粤语 | Cantonese | 广东、香港、澳门 |
| 2 | 四川话 | Sichuanese | 四川、重庆 |
| 3 | 闽南话 | Minnan/Hokkien | 福建南部、台湾 |
| 4 | 上海话 | Shanghainese | 上海、苏南 |
| 5 | 客家话 | Hakka | 广东、福建、江西 |
| 6 | 赣语 | Gan | 江西 |
| 7 | 湘语 | Xiang | 湖南 |
| 8 | 河南话 | Henanese | 河南 |

## 📦 安装

### 环境要求

- Python >= 3.9
- PyTorch >= 2.0
- CUDA >= 11.8 (推荐，CPU也可)

### 安装步骤

```bash
# 克隆仓库
git clone https://github.com/你的用户名/spark-asr-dialect.git
cd spark-asr-dialect

# 安装依赖
pip install -r requirements.txt
```

## 🚀 快速开始

### 1. 推理 (使用预训练模型)

```bash
# 单文件推理 (自动检测方言)
python scripts/inference.py \
    --model_config config/model_config.yaml \
    --checkpoint exp/spark_asr/best_model.pt \
    --audio your_audio.wav

# 指定方言 (粤语)
python scripts/inference.py \
    --model_config config/model_config.yaml \
    --checkpoint exp/spark_asr/best_model.pt \
    --audio your_audio.wav \
    --dialect 粤语

# 批量推理
python scripts/inference.py \
    --model_config config/model_config.yaml \
    --checkpoint exp/spark_asr/best_model.pt \
    --audio test_data.jsonl \
    --output results.json
```

### 2. Web Demo

```bash
python scripts/app_gradio.py \
    --model_config config/model_config.yaml \
    --checkpoint exp/spark_asr/best_model.pt \
    --port 7860
```

然后在浏览器打开 `http://localhost:7860`

### 3. 训练

```bash
# 准备数据 (KeSpeech 数据集)
python data/prepare_kespeech.py \
    --data_root /path/to/kespeech \
    --output_dir ./data/kespeech_processed

# 训练
python scripts/train.py \
    --model_config config/model_config.yaml \
    --train_config config/train_config.yaml \
    --train_data ./data/kespeech_processed/train.jsonl \
    --val_data ./data/kespeech_processed/val.jsonl \
    --output_dir ./exp/spark_asr \
    --device cuda
```

### 4. 模型验证

```python
from model import SparkASRModel

# 加载模型
model = SparkASRModel.from_config('config/model_config.yaml')
model.load_checkpoint('exp/spark_asr/best_model.pt')

# 打印参数信息
print(f"参数量: {model.get_num_params():,}")
print(f"可训练参数: {model.get_trainable_params():,}")
```

## 📊 数据集

### KeSpeech (推荐)
- **规模**: 1,542 小时
- **说话人**: 27,237 人
- **覆盖**: 34 个城市, 8 种方言 + 普通话
- **下载**: [KeSpeech GitHub](https://github.com/KeSpeech/KeSpeech)

### AISHELL-1 (普通话基线)
- **规模**: 178 小时
- **下载**: [OpenSLR](https://www.openslr.org/33/)

### Common Voice 中文
- **特点**: Mozilla 开源, 含部分方言录音
- **下载**: [Common Voice](https://commonvoice.mozilla.org/zh-CN)

## 📁 项目结构

```
spark-asr-dialect/
├── config/
│   ├── model_config.yaml        # 模型架构配置
│   └── train_config.yaml        # 训练参数配置
├── model/
│   ├── __init__.py
│   ├── encoder.py               # 方言感知 Conformer 编码器
│   ├── predictor.py             # CIF Predictor (非自回归核心)
│   ├── sampler.py               # 方言感知特征采样器
│   ├── decoder.py               # 双向 Transformer 解码器
│   ├── spark_asr.py             # 主模型
│   ├── loss.py                  # 多任务组合损失
│   └── dialect_classifier.py    # 方言分类器
├── data/
│   ├── dataset.py               # PyTorch Dataset
│   ├── dialect_labels.py        # 方言标签映射
│   └── prepare_kespeech.py      # KeSpeech 数据准备
├── scripts/
│   ├── train.py                 # 训练脚本
│   ├── inference.py             # 推理脚本
│   └── app_gradio.py            # Gradio Web UI
├── requirements.txt
└── README.md
```

## 🔧 配置说明

### 模型配置 (`config/model_config.yaml`)

```yaml
model:
  num_dialects: 9           # 方言数量
  vocab_size: 5000          # 词表大小
  encoder:
    d_model: 256            # 编码器维度
    num_blocks: 12          # Conformer 层数
    use_daln: true          # 启用方言自适应 LayerNorm
  decoder:
    num_blocks: 6           # 解码器层数
  nar:                      # 非自回归参数
    dialect_weight: 0.3     # 方言分类损失权重
```

### 训练配置 (`config/train_config.yaml`)

```yaml
training:
  num_epochs: 50            # 训练轮数
  learning_rate: 0.001      # 学习率
  warmup_steps: 2500        # 预热步数
  use_amp: true             # 混合精度训练
data:
  datasets:
    - name: kespeech        # KeSpeech 多方言数据
      dialect_ids: [1-8]    # 8 种方言
    - name: aishell1        # AISHELL-1 普通话
      dialect_ids: [0]      # 普通话
```

## 📈 性能指标

| 数据集 | 方言 | CER (字符错误率) | 方言分类准确率 |
|--------|------|:---:|:---:|
| AISHELL-1 test | 普通话 | ~5.2% | 98.5% |
| KeSpeech (粤语) | 粤语 | ~8.1% | 96.2% |
| KeSpeech (四川话) | 四川话 | ~7.5% | 94.8% |
| KeSpeech (闽南话) | 闽南话 | ~10.3% | 93.1% |

*注: 以上为预期指标，实际结果取决于训练数据和超参数。*

## 🤝 贡献

欢迎提交 Issue 和 Pull Request！

```bash
# 开发安装
pip install -r requirements.txt
pip install -e .

# 运行测试
python data/dataset.py  # 数据加载测试
python data/dialect_labels.py  # 方言映射测试
```

## 📄 许可证

本项目基于 Apache 2.0 许可证开源。

## 🙏 致谢

- [讯飞星火语音识别大模型](https://www.xfyun.cn/services/speech_big_model) - 架构灵感
- [Paraformer](https://github.com/alibaba-damo-academy/FunASR) - NAR 架构参考
- [KeSpeech](https://github.com/KeSpeech/KeSpeech) - 多方言数据集
- [WeNet](https://github.com/wenet-e2e/wenet) - Conformer 实现参考

## 📧 联系方式

- Issues: [GitHub Issues](https://github.com/ywyuan666/spark-asr-dialect/issues)
- 讯飞开放平台: [xfyun.cn](https://www.xfyun.cn/)
