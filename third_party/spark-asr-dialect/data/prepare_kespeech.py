"""
KeSpeech 数据集准备脚本

KeSpeech 是一个开源的普通话及其八大方言语料库:
- 1,542 小时语音数据
- 27,237 位说话人
- 34 个中国城市
- 8 种方言 + 普通话

数据来源: https://github.com/KeSpeech/KeSpeech

此脚本将原始 KeSpeech 数据转换为训练格式 (JSONL)
"""

import os
import sys
import json
import argparse
from pathlib import Path
from typing import List, Dict
import csv

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from data.dialect_labels import get_dialect_id, DIALECT_ID_TO_NAME


def prepare_kespeech(data_root: str, output_dir: str, 
                     split: str = 'train', val_ratio: float = 0.05):
    """
    准备 KeSpeech 数据集
    
    KeSpeech 目录结构 (预期):
    data_root/
    ├── metadata.csv       # 包含: utt_id, wav_path, text, dialect, speaker, city
    ├── wav/               # 音频文件
    │   ├── speaker_001/
    │   │   ├── utt_001.wav
    │   │   └── ...
    │   └── ...
    └── train.csv / test.csv  (可选: 预设的 train/test 划分)

    Args:
        data_root: KeSpeech 数据根目录
        output_dir: 输出目录
        split: 'train' | 'test' | 'all'
        val_ratio: 验证集比例
    """
    data_root = Path(data_root)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. 查找元数据文件
    metadata_file = _find_metadata(data_root)
    if metadata_file is None:
        print("[ERROR] 未找到 metadata 文件！")
        print("请确保以下文件之一存在:")
        print(f"  {data_root / 'metadata.csv'}")
        print(f"  {data_root / 'train.csv'}")
        print(f"  {data_root / 'data.csv'}")
        return

    print(f"[INFO] 使用元数据: {metadata_file}")

    # 2. 读取元数据
    entries = _read_metadata(metadata_file, data_root)
    print(f"[INFO] 读取到 {len(entries)} 条记录")

    # 3. 统计方言分布
    dialect_stats = {}
    for entry in entries:
        did = entry['dialect_id']
        dialect_stats[did] = dialect_stats.get(did, 0) + 1

    print("[INFO] 方言分布:")
    for did, count in sorted(dialect_stats.items()):
        name = DIALECT_ID_TO_NAME.get(did, f"未知({did})")
        print(f"  [{did}] {name}: {count} 条 ({count/len(entries)*100:.1f}%)")

    # 4. 划分训练/验证/测试集
    if split == 'all':
        train_entries = entries
        val_entries = []
        test_entries = []
    else:
        # 按说话人分层划分 (同一说话人的数据不会跨集)
        train_entries, val_entries = _split_by_speaker(entries, val_ratio)
        test_entries = [] if split == 'train' else entries

    print(f"[INFO] 训练集: {len(train_entries)} 条")
    if val_entries:
        print(f"[INFO] 验证集: {len(val_entries)} 条")
    if test_entries:
        print(f"[INFO] 测试集: {len(test_entries)} 条")

    # 5. 写入 JSONL
    _write_jsonl(train_entries, output_dir / 'train.jsonl')
    if val_entries:
        _write_jsonl(val_entries, output_dir / 'val.jsonl')
    if test_entries:
        _write_jsonl(test_entries, output_dir / 'test.jsonl')

    # 6. 生成统计报告
    _generate_report(train_entries, val_entries, output_dir / 'data_report.txt')

    print(f"\n[SUCCESS] 数据准备完成！输出目录: {output_dir}")
    print(f"  - {output_dir / 'train.jsonl'}")
    if val_entries:
        print(f"  - {output_dir / 'val.jsonl'}")


def _find_metadata(data_root: Path) -> Path:
    """查找元数据文件"""
    candidates = [
        data_root / 'metadata.csv',
        data_root / 'train.csv',
        data_root / 'data.csv',
        data_root / 'all.csv',
        data_root / 'kespeech.csv',
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    
    # 递归查找 CSV
    for csv_file in data_root.glob('*.csv'):
        return csv_file
    
    return None


def _read_metadata(metadata_file: Path, data_root: Path) -> List[Dict]:
    """读取元数据文件"""
    entries = []
    
    with open(metadata_file, 'r', encoding='utf-8') as f:
        # 检测分隔符
        first_line = f.readline().strip()
        delimiter = '\t' if '\t' in first_line else ','
        f.seek(0)
        
        reader = csv.DictReader(f, delimiter=delimiter)
        
        for row in reader:
            # 标准化列名 (支持不同的命名约定)
            utt_id = row.get('utt_id', row.get('id', row.get('utt', '')))
            wav_path = row.get('wav_path', row.get('wav', row.get('path', row.get('audio_path', ''))))
            text = row.get('text', row.get('transcription', row.get('transcript', '')))
            dialect = row.get('dialect', row.get('dialect_name', row.get('accent', '普通话')))
            speaker = row.get('speaker', row.get('speaker_id', row.get('spk', utt_id)))
            city = row.get('city', row.get('location', ''))

            if not wav_path or not text:
                continue

            # 解析音频路径
            if not os.path.isabs(wav_path):
                wav_path = str(data_root / wav_path)

            # 如果文件不存在，尝试在 wav/ 目录下查找
            if not os.path.exists(wav_path):
                alt_path = data_root / 'wav' / wav_path
                if alt_path.exists():
                    wav_path = str(alt_path)
                else:
                    # 尝试按 utt_id 查找
                    for ext in ['.wav', '.flac', '.mp3']:
                        alt = data_root / 'wav' / f"{utt_id}{ext}"
                        if alt.exists():
                            wav_path = str(alt)
                            break

            dialect_id = get_dialect_id(dialect)

            entries.append({
                'audio': wav_path,
                'text': text.strip(),
                'dialect_id': dialect_id,
                'dialect_name': dialect,
                'speaker': speaker,
                'city': city,
            })

    return entries


def _split_by_speaker(entries: List[Dict], val_ratio: float):
    """按说话人分层划分"""
    # 按说话人分组
    speaker_groups = {}
    for entry in entries:
        spk = entry['speaker']
        if spk not in speaker_groups:
            speaker_groups[spk] = []
        speaker_groups[spk].append(entry)

    # 随机选择 val 说话人
    import random
    random.seed(42)
    speakers = list(speaker_groups.keys())
    random.shuffle(speakers)

    n_val = max(1, int(len(speakers) * val_ratio))
    val_speakers = set(speakers[:n_val])
    train_speakers = set(speakers[n_val:])

    train_entries = []
    val_entries = []
    for spk, spk_entries in speaker_groups.items():
        if spk in val_speakers:
            val_entries.extend(spk_entries)
        else:
            train_entries.extend(spk_entries)

    return train_entries, val_entries


def _write_jsonl(entries: List[Dict], output_path: Path):
    """写入 JSONL 文件"""
    with open(output_path, 'w', encoding='utf-8') as f:
        for entry in entries:
            json_line = {
                'audio': entry['audio'],
                'text': entry['text'],
                'dialect_id': entry['dialect_id'],
            }
            f.write(json.dumps(json_line, ensure_ascii=False) + '\n')


def _generate_report(train_entries, val_entries, report_path: Path):
    """生成数据统计报告"""
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write("=" * 60 + "\n")
        f.write("Spark ASR Dialect - KeSpeech 数据统计报告\n")
        f.write("=" * 60 + "\n\n")

        all_entries = train_entries + (val_entries or [])
        f.write(f"总记录数: {len(all_entries)}\n")
        f.write(f"训练集: {len(train_entries)} 条\n")
        if val_entries:
            f.write(f"验证集: {len(val_entries)} 条\n\n")

        # 方言分布
        f.write("方言分布:\n")
        f.write("-" * 40 + "\n")
        dialect_stats = {}
        for entry in all_entries:
            did = entry['dialect_id']
            dialect_stats[did] = dialect_stats.get(did, 0) + 1

        for did, count in sorted(dialect_stats.items()):
            name = DIALECT_ID_TO_NAME.get(did, f"未知({did})")
            pct = count / len(all_entries) * 100
            f.write(f"  [{did}] {name}: {count} 条 ({pct:.1f}%)\n")

        # 文本统计
        all_texts = [e['text'] for e in all_entries]
        all_chars = ''.join(all_texts)
        unique_chars = set(all_chars)
        f.write(f"\n文本统计:\n")
        f.write(f"  总字符数: {len(all_chars)}\n")
        f.write(f"  唯一字符数: {len(unique_chars)}\n")
        f.write(f"  平均文本长度: {sum(len(t) for t in all_texts)/len(all_texts):.1f} 字符\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="准备 KeSpeech 数据集")
    parser.add_argument('--data_root', type=str, required=True,
                        help='KeSpeech 数据根目录')
    parser.add_argument('--output_dir', type=str, default='./data/kespeech_processed',
                        help='输出目录')
    parser.add_argument('--split', type=str, default='train',
                        choices=['train', 'test', 'all'],
                        help='数据集划分')
    parser.add_argument('--val_ratio', type=float, default=0.05,
                        help='验证集比例')

    args = parser.parse_args()
    prepare_kespeech(args.data_root, args.output_dir, args.split, args.val_ratio)
