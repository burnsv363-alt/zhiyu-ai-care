"""
Spark ASR Dialect - 推理脚本

支持:
- 单文件/批量推理
- 方言自动检测 或 手动指定
- 多种解码策略 (Greedy / CTC / Rescoring)
- 结果输出 (文本 / JSON)
"""

import os
import sys
import argparse
import yaml
import torch
import json
import time
from pathlib import Path
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).parent.parent))

from model import SparkASRModel
from data.dataset import SparkASRDataset
from data.dialect_labels import get_dialect_id, get_dialect_name, DIALECT_ID_TO_NAME


def parse_args():
    parser = argparse.ArgumentParser(description="Spark ASR Dialect 推理")
    parser.add_argument('--model_config', type=str, default='config/model_config.yaml',
                        help='模型配置文件')
    parser.add_argument('--checkpoint', type=str, required=True,
                        help='模型 checkpoint 路径')
    parser.add_argument('--audio', type=str, required=True,
                        help='音频文件路径或 JSONL 数据文件')
    parser.add_argument('--dialect', type=str, default=None,
                        help='方言名称 (不提供则自动检测)')
    parser.add_argument('--output', type=str, default=None,
                        help='输出文件路径 (JSON 格式)')
    parser.add_argument('--device', type=str, default='cuda',
                        help='推理设备')
    parser.add_argument('--batch_size', type=int, default=1,
                        help='批量推理 batch size')
    return parser.parse_args()


def load_model(model_config_path, checkpoint_path, device):
    """加载模型"""
    print(f"[INFO] 加载模型配置: {model_config_path}")
    print(f"[INFO] 加载 checkpoint: {checkpoint_path}")
    
    model = SparkASRModel.from_config(model_config_path).to(device)
    epoch, loss = model.load_checkpoint(checkpoint_path)
    model.eval()
    
    n_params = model.get_num_params()
    print(f"[INFO] 模型参数量: {n_params:,} (~{n_params/1e6:.1f}M)")
    print(f"[INFO] 训练 epoch: {epoch}, loss: {loss}")
    
    return model


def token_ids_to_text(token_ids, vocab=None):
    """将 token IDs 转为文本 (简单字符映射)"""
    text = []
    for tid in token_ids:
        if tid <= 0:
            continue
        # 反向映射: 中文字符
        if 100 <= tid < 20000:
            ch = chr(tid - 100 + 0x4E00)
            if 0x4E00 <= ord(ch) <= 0x9FFF:
                text.append(ch)
                continue
        # ASCII 字符
        if 20000 <= tid < 30000:
            ch = chr(tid - 20000)
            if 0x0020 <= ord(ch) <= 0x007E:
                text.append(ch)
                continue
    
    return ''.join(text)


def recognize_single(model, audio_path, device, dialect_id=None):
    """单文件推理"""
    # 提取 Fbank
    import torchaudio
    import torchaudio.compliance.kaldi as kaldi
    
    waveform, sr = torchaudio.load(audio_path)
    if waveform.shape[0] > 1:
        waveform = waveform[0]
    waveform = waveform.unsqueeze(0)
    
    if sr != 16000:
        resampler = torchaudio.transforms.Resample(sr, 16000)
        waveform = resampler(waveform)
    
    feats = kaldi.fbank(
        waveform,
        num_mel_bins=80,
        frame_length=25,
        frame_shift=10,
        sample_frequency=16000,
    ).unsqueeze(0).to(device)  # [1, T, 80]
    
    # 推理
    start_time = time.time()
    
    if dialect_id is not None:
        dialect_tensor = torch.tensor([dialect_id], dtype=torch.long, device=device)
    else:
        dialect_tensor = None
    
    hyps, scores, pred_lengths, detected_dialect = model.recognize(
        feats, dialect_ids=dialect_tensor
    )
    
    elapsed = time.time() - start_time
    rt_factor = elapsed / (feats.size(1) * 0.01)  # 实时率
    
    # 解码
    hyp_ids = hyps[0].cpu().tolist()
    text = token_ids_to_text(hyp_ids)
    
    dialect_name = get_dialect_name(detected_dialect[0].item())
    
    result = {
        'text': text,
        'dialect': dialect_name,
        'dialect_id': detected_dialect[0].item(),
        'score': scores[0].item(),
        'rtf': rt_factor,
        'audio_path': audio_path,
    }
    
    return result


def recognize_batch(model, data_path, device, dialect_id=None):
    """批量推理 (从 JSONL)"""
    results = []
    
    dataset = SparkASRDataset(
        data_path=data_path,
        config={'sample_rate': 16000, 'frame_length': 25, 'frame_shift': 10, 'n_mels': 80},
        dialect_id=dialect_id or 0,
        data_format='jsonl',
    )
    
    for i in tqdm(range(len(dataset)), desc="批量推理"):
        item = dataset[i]
        feats = item['feats'].unsqueeze(0).to(device)
        ref_text = item['text']
        true_dialect = item['dialect_id']
        
        dialect_tensor = torch.tensor([true_dialect], device=device) if dialect_id is None else None
        
        hyps, scores, pred_lengths, detected_dialect = model.recognize(
            feats, dialect_ids=dialect_tensor
        )
        
        hyp_ids = hyps[0].cpu().tolist()
        pred_text = token_ids_to_text(hyp_ids)
        
        results.append({
            'audio_path': item['audio_path'],
            'reference': ref_text,
            'prediction': pred_text,
            'true_dialect': get_dialect_name(true_dialect),
            'detected_dialect': get_dialect_name(detected_dialect[0].item()),
            'score': scores[0].item(),
        })
    
    return results


def main():
    args = parse_args()
    device = torch.device(args.device if torch.cuda.is_available() else 'cpu')
    print(f"[INFO] 使用设备: {device}")
    
    # 加载模型
    model = load_model(args.model_config, args.checkpoint, device)
    
    # 方言ID
    dialect_id = None
    if args.dialect:
        dialect_id = get_dialect_id(args.dialect)
        print(f"[INFO] 指定方言: {get_dialect_name(dialect_id)} (ID={dialect_id})")
    else:
        print("[INFO] 方言自动检测模式")
    
    # 判断输入类型
    audio_path = Path(args.audio)
    
    if audio_path.suffix == '.jsonl':
        # 批量推理
        print(f"[INFO] 批量推理模式: {args.audio}")
        results = recognize_batch(model, args.audio, device, dialect_id)
        
        # 统计
        if results:
            correct_dialect = sum(
                1 for r in results 
                if r['true_dialect'] == r['detected_dialect']
            )
            print(f"\n[INFO] 推理完成: {len(results)} 条")
            print(f"[INFO] 方言分类准确率: {correct_dialect}/{len(results)} "
                  f"({correct_dialect/len(results)*100:.1f}%)")
    else:
        # 单文件推理
        print(f"[INFO] 单文件推理: {args.audio}")
        result = recognize_single(model, str(audio_path), device, dialect_id)
        results = [result]
        
        print(f"\n{'='*60}")
        print(f"识别结果:")
        print(f"  文本: {result['text']}")
        print(f"  方言: {result['dialect']}")
        print(f"  置信度: {result['score']:.4f}")
        print(f"  实时率: {result['rtf']:.3f}x")
        print(f"{'='*60}")
    
    # 输出结果
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"[INFO] 结果已保存至: {output_path}")


if __name__ == "__main__":
    main()
