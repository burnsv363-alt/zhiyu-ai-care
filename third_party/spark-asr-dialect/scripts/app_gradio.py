"""
Spark ASR Dialect - Gradio Web UI

功能:
- 麦克风实时录音识别
- 音频文件上传识别
- 方言自动检测 + 手动选择
- 实时显示识别文字和方言类型
- 支持历史记录
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import gradio as gr
import torch
import torchaudio
import torchaudio.compliance.kaldi as kaldi
import numpy as np
import yaml
import time
import json

from model import SparkASRModel
from data.dialect_labels import (
    DIALECT_ID_TO_NAME, get_dialect_id, get_dialect_name, NUM_DIALECTS
)

# 全局模型
MODEL = None
DEVICE = None
CONFIG = None


def load_model_once(model_config_path, checkpoint_path, device_str='cuda'):
    """加载模型 (全局单例)"""
    global MODEL, DEVICE, CONFIG
    if MODEL is not None:
        return MODEL
    
    device = torch.device(device_str if torch.cuda.is_available() else 'cpu')
    print(f"[INFO] 加载模型到 {device}...")
    
    with open(model_config_path, 'r', encoding='utf-8') as f:
        CONFIG = yaml.safe_load(f)
    
    MODEL = SparkASRModel(CONFIG).to(device)
    epoch, loss = MODEL.load_checkpoint(checkpoint_path)
    MODEL.eval()
    
    n_params = MODEL.get_num_params()
    print(f"[INFO] 模型加载完成! 参数量: {n_params:,} (~{n_params/1e6:.1f}M)")
    print(f"[INFO] Checkpoint: epoch={epoch}, loss={loss}")
    
    DEVICE = device
    return MODEL


def token_ids_to_text(token_ids):
    """Token IDs → 文本"""
    text = []
    for tid in token_ids:
        if tid <= 0:
            continue
        if 100 <= tid < 20000:
            ch = chr(tid - 100 + 0x4E00)
            if 0x4E00 <= ord(ch) <= 0x9FFF:
                text.append(ch)
                continue
        if 20000 <= tid < 30000:
            ch = chr(tid - 20000)
            if 0x0020 <= ord(ch) <= 0x007E:
                text.append(ch)
                continue
    return ''.join(text)


def recognize_audio(audio_path, dialect_choice):
    """
    识别音频
    
    Args:
        audio_path: 音频文件路径 (Gradio 录音或上传)
        dialect_choice: 方言选择 ("auto" 或方言名称)
    Returns:
        (识别文本, 方言名称, 置信度, 实时率, 历史记录更新)
    """
    if MODEL is None:
        return "模型未加载！请先加载模型。", "", 0.0, 0.0, []
    
    try:
        # 加载音频
        waveform, sr = torchaudio.load(audio_path)
        if waveform.shape[0] > 1:
            waveform = waveform[0]
        waveform = waveform.unsqueeze(0)  # [1, T_audio]
        
        # 计算音频时长
        audio_duration = waveform.size(1) / sr
        if audio_duration < 0.5:
            return "音频太短（<0.5秒），请录制更长的语音。", "", 0.0, 0.0, []
        
        # 重采样
        if sr != 16000:
            resampler = torchaudio.transforms.Resample(sr, 16000)
            waveform = resampler(waveform)
        
        # 提取 Fbank
        feats = kaldi.fbank(
            waveform,
            num_mel_bins=80,
            frame_length=25,
            frame_shift=10,
            sample_frequency=16000,
        ).unsqueeze(0).to(DEVICE)  # [1, T, 80]
        
        # 方言选择
        if dialect_choice == "自动检测":
            dialect_tensor = None
        else:
            dialect_id = get_dialect_id(dialect_choice)
            dialect_tensor = torch.tensor([dialect_id], dtype=torch.long, device=DEVICE)
        
        # 推理
        start_time = time.time()
        with torch.no_grad():
            hyps, scores, pred_lengths, detected_dialect = MODEL.recognize(
                feats, dialect_ids=dialect_tensor
            )
        elapsed = time.time() - start_time
        rtf = elapsed / audio_duration if audio_duration > 0 else 0
        
        # 解码
        hyp_ids = hyps[0].cpu().tolist()
        text = token_ids_to_text(hyp_ids)
        dialect_name = get_dialect_name(detected_dialect[0].item())
        score = scores[0].item()
        
        # 生成输出信息
        result_text = text if text else "(未识别到文字)"
        dialect_info = f"🎤 检测方言: {dialect_name}"
        score_info = f"置信度: {score:.3f} | 实时率: {rtf:.2f}x | 音频时长: {audio_duration:.1f}s"
        
        # 历史记录
        history_entry = {
            "time": time.strftime("%H:%M:%S"),
            "text": result_text,
            "dialect": dialect_name,
            "score": f"{score:.3f}",
            "duration": f"{audio_duration:.1f}s",
        }
        
        return result_text, dialect_name, f"{score:.3f}", f"{rtf:.2f}x", history_entry
    
    except Exception as e:
        return f"识别出错: {str(e)}", "错误", "0.0", "0.0", []


def create_ui(model_config_path, checkpoint_path):
    """创建 Gradio UI"""
    # 加载模型
    model = load_model_once(model_config_path, checkpoint_path)
    
    # 方言选项
    dialect_choices = ["自动检测"] + [
        DIALECT_ID_TO_NAME[i].split(" ")[0] 
        for i in range(NUM_DIALECTS)
    ]
    
    # 主题
    theme = gr.themes.Soft(
        primary_hue="blue",
        secondary_hue="gray",
        neutral_hue="slate",
    )
    
    with gr.Blocks(theme=theme, title="讯飞星火 · 方言语音识别") as demo:
        gr.Markdown(
            """
            # 🎙️ 讯飞星火 · 方言语音识别 (Spark ASR Dialect)
            
            ### 支持 9 种方言/语言变体的非自回归语音识别系统
            
            粤语 · 四川话 · 闽南话 · 上海话 · 客家话 · 赣语 · 湘语 · 河南话 · 普通话
            
            基于讯飞星火语音识别大模型架构，采用 **方言感知 Conformer 编码器** + **并行非自回归解码**，
            实现高速、高精度的多方言语音识别。
            """
        )
        
        with gr.Row():
            with gr.Column(scale=2):
                # 音频输入
                audio_input = gr.Audio(
                    label="🎵 音频输入",
                    type="filepath",
                    sources=["microphone", "upload"],
                )
                
                dialect_dropdown = gr.Dropdown(
                    choices=dialect_choices,
                    value="自动检测",
                    label="🗣️ 方言选择",
                    info="选择「自动检测」让模型自行判断方言类型",
                )
                
                with gr.Row():
                    recognize_btn = gr.Button("🔍 开始识别", variant="primary", size="lg")
                    clear_btn = gr.Button("🗑️ 清空", variant="secondary")
            
            with gr.Column(scale=3):
                # 结果展示
                text_output = gr.Textbox(
                    label="📝 识别结果",
                    placeholder="等待识别...",
                    lines=4,
                    interactive=False,
                )
                
                with gr.Row():
                    dialect_output = gr.Textbox(
                        label="🏷️ 方言类型",
                        value="-",
                        interactive=False,
                    )
                    score_output = gr.Textbox(
                        label="📊 置信度",
                        value="-",
                        interactive=False,
                    )
                    rtf_output = gr.Textbox(
                        label="⚡ 实时率",
                        value="-",
                        interactive=False,
                    )
        
        # 历史记录
        with gr.Accordion("📜 识别历史", open=False):
            history = gr.JSON(label="历史记录", value=[])
        
        # 状态管理
        history_state = gr.State([])
        
        # 事件绑定
        def on_recognize(audio, dialect, history_list):
            text, dialect_name, score, rtf, new_entry = recognize_audio(audio, dialect)
            
            # 更新历史
            if new_entry:
                history_list = [new_entry] + history_list
                history_list = history_list[:50]  # 最多保留50条
            
            # 格式化输出
            full_output = text
            if dialect_name != "错误":
                full_output = text
            
            return full_output, dialect_name, score, rtf, history_list
        
        def on_clear():
            return None, "-", "-", "-", []
        
        recognize_btn.click(
            fn=on_recognize,
            inputs=[audio_input, dialect_dropdown, history_state],
            outputs=[text_output, dialect_output, score_output, rtf_output, history],
        )
        
        clear_btn.click(
            fn=on_clear,
            inputs=[],
            outputs=[audio_input, text_output, dialect_output, score_output, rtf_output, history],
        )
        
        # 页脚
        gr.Markdown(
            """
            ---
            ### 📖 使用说明
            
            1. **录音**: 点击「🎵 音频输入」录音按钮开始说话
            2. **上传**: 或拖拽/点击上传 `.wav`, `.mp3`, `.flac` 等音频文件
            3. **选择方言**: 指定方言或使用「自动检测」
            4. **点击识别**: 等待结果输出
            
            ### 🔬 技术特点
            
            | 特性 | 说明 |
            |------|------|
            | 架构 | Dialect-Aware Conformer + CIF + 并行双向解码 |
            | 速度 | 非自回归解码 (NAR)，比传统AR快 10-50x |
            | 方言 | 方言嵌入 + 方言自适应 LayerNorm + 方言分类辅助任务 |
            | 参数量 | ~55M (轻量级，可轻松部署) |
            """
        )
    
    return demo


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Spark ASR Dialect - Web Demo")
    parser.add_argument('--model_config', type=str, default='config/model_config.yaml')
    parser.add_argument('--checkpoint', type=str, default='exp/spark_asr/best_model.pt')
    parser.add_argument('--port', type=int, default=7860)
    parser.add_argument('--share', action='store_true', help='生成公开分享链接')
    
    args = parser.parse_args()
    
    demo = create_ui(args.model_config, args.checkpoint)
    demo.launch(
        server_name="0.0.0.0",
        server_port=args.port,
        share=args.share,
    )
