"""
Spark ASR Dialect - PyTorch Dataset 和 DataLoader

支持的数据集格式:
1. KeSpeech (JSONL + 音频文件)
2. AISHELL-1 (标准 Kaldi 格式: wav.scp + text)
3. Common Voice (TSV)

每条数据: (音频路径, 文本token序列, 方言ID, 文本原始内容)
"""

import torch
from torch.utils.data import Dataset, DataLoader
from torch.nn.utils.rnn import pad_sequence
import torchaudio
import torchaudio.compliance.kaldi as kaldi
import json
import os
import random
import numpy as np
from pathlib import Path


class SparkASRDataset(Dataset):
    """
    多方言语音识别数据集
    
    统一的数据接口，支持多种数据格式:
    - jsonl: 每行 {"audio": "path.wav", "text": "文本", "dialect": "粤语"}
    - kaldi: wav.scp + text (+ dialect 可选)
    - common_voice: tsv 格式
    """
    def __init__(self, data_path, config, dialect_id=0, 
                 tokenizer=None, data_format='jsonl'):
        """
        Args:
            data_path: 数据文件路径或目录路径
            config: 全局配置 (model + train)
            dialect_id: 默认方言ID
            tokenizer: 文本转token的函数
            data_format: 'jsonl' | 'kaldi' | 'tsv'
        """
        self.config = config
        self.default_dialect_id = dialect_id
        self.tokenizer = tokenizer
        self.data_format = data_format

        # 音频参数
        self.sample_rate = config.get('sample_rate', 16000)
        self.frame_length = config.get('frame_length', 25)
        self.frame_shift = config.get('frame_shift', 10)
        self.n_mels = config.get('n_mels', 80)
        self.dither = config.get('dither', 0.1)

        # SpecAugment 配置
        spec_aug_conf = config.get('spec_aug_conf', None)
        self.spec_augment = spec_aug_conf is not None
        if self.spec_augment:
            self.freq_mask_num = spec_aug_conf.get('freq_mask_num', 2)
            self.freq_mask_width = spec_aug_conf.get('freq_mask_width', 10)
            self.time_mask_num = spec_aug_conf.get('time_mask_num', 2)
            self.time_mask_width = spec_aug_conf.get('time_mask_width', 50)

        # 加载数据
        self.data = self._load_data(data_path)
        print(f"  [SparkASRDataset] 加载 {len(self.data)} 条数据 "
              f"from {data_path} (dialect_id={dialect_id})")

    def __len__(self):
        return len(self.data)

    def __getitem__(self, idx):
        item = self.data[idx]
        audio_path = item['audio']
        text = item['text']
        dialect_id = item.get('dialect_id', self.default_dialect_id)

        # 加载音频并提取 Fbank
        try:
            feats = self._extract_fbank(audio_path)
        except Exception as e:
            print(f"  [WARNING] 加载音频失败 {audio_path}: {e}")
            # 返回零特征作为 fallback
            feats = torch.zeros(100, self.n_mels)
            text = ""
            dialect_id = 0

        # 文本 → Token IDs
        if self.tokenizer is not None:
            tokens = self.tokenizer(text)
        else:
            tokens = self._char_to_ids(text)

        tokens = torch.tensor(tokens, dtype=torch.long)

        return {
            'feats': feats,            # [T, 80] Fbank特征
            'tokens': tokens,          # [U] token IDs
            'dialect_id': dialect_id,  # int 方言ID
            'text': text,              # str 原始文本
            'audio_path': audio_path,  # str 音频路径
        }

    def _load_data(self, data_path):
        """加载不同格式的数据"""
        if self.data_format == 'jsonl':
            return self._load_jsonl(data_path)
        elif self.data_format == 'kaldi':
            return self._load_kaldi(data_path)
        elif self.data_format == 'tsv':
            return self._load_tsv(data_path)
        else:
            raise ValueError(f"不支持的数据格式: {self.data_format}")

    def _load_jsonl(self, path):
        """加载 JSONL 格式数据"""
        data = []
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                    data.append({
                        'audio': item['audio'],
                        'text': item.get('text', item.get('transcription', '')),
                        'dialect_id': item.get('dialect_id', self.default_dialect_id),
                    })
                except json.JSONDecodeError:
                    continue
        return data

    def _load_kaldi(self, data_dir):
        """加载 Kaldi 格式数据 (wav.scp + text + dialect)"""
        data = []
        data_dir = Path(data_dir)

        # 读取 wav.scp: utt_id → audio_path
        wav_dict = {}
        wav_scp = data_dir / 'wav.scp'
        if wav_scp.exists():
            with open(wav_scp, 'r', encoding='utf-8') as f:
                for line in f:
                    parts = line.strip().split(maxsplit=1)
                    if len(parts) == 2:
                        wav_dict[parts[0]] = parts[1]

        # 读取 text: utt_id → transcription
        text_dict = {}
        text_file = data_dir / 'text'
        if text_file.exists():
            with open(text_file, 'r', encoding='utf-8') as f:
                for line in f:
                    parts = line.strip().split(maxsplit=1)
                    if len(parts) == 2:
                        text_dict[parts[0]] = parts[1]

        # 读取 dialect (可选): utt_id → dialect_name
        dialect_dict = {}
        dialect_file = data_dir / 'dialect'
        if dialect_file.exists():
            with open(dialect_file, 'r', encoding='utf-8') as f:
                for line in f:
                    parts = line.strip().split(maxsplit=1)
                    if len(parts) == 2:
                        dialect_dict[parts[0]] = parts[1]

        # 组装数据
        for utt_id, audio_path in wav_dict.items():
            text = text_dict.get(utt_id, '')
            dialect_id = self.default_dialect_id
            if utt_id in dialect_dict:
                from .dialect_labels import get_dialect_id
                dialect_id = get_dialect_id(dialect_dict[utt_id])

            data.append({
                'audio': audio_path,
                'text': text,
                'dialect_id': dialect_id,
            })

        return data

    def _load_tsv(self, path):
        """加载 Common Voice TSV 格式"""
        data = []
        with open(path, 'r', encoding='utf-8') as f:
            header = f.readline().strip().split('\t')
            path_idx = header.index('path') if 'path' in header else 0
            sentence_idx = header.index('sentence') if 'sentence' in header else 1

            for line in f:
                parts = line.strip().split('\t')
                if len(parts) >= 2:
                    data.append({
                        'audio': parts[path_idx],
                        'text': parts[sentence_idx],
                        'dialect_id': self.default_dialect_id,
                    })
        return data

    def _extract_fbank(self, audio_path):
        """提取 80 维 Fbank 特征"""
        waveform, sr = torchaudio.load(audio_path)

        # 如果多声道，取第一个
        if waveform.shape[0] > 1:
            waveform = waveform[0]
        waveform = waveform.unsqueeze(0)  # [1, T_audio]

        # 重采样 (如果需要)
        if sr != self.sample_rate:
            resampler = torchaudio.transforms.Resample(sr, self.sample_rate)
            waveform = resampler(waveform)

        # 提取 Fbank (使用 Kaldi 兼容的方式)
        feats = kaldi.fbank(
            waveform,
            num_mel_bins=self.n_mels,
            frame_length=self.frame_length,
            frame_shift=self.frame_shift,
            dither=self.dither,
            sample_frequency=self.sample_rate,
            use_energy=False,
        )  # [T, n_mels]

        # SpecAugment (仅训练时)
        if self.spec_augment:
            feats = self._spec_augment(feats)

        return feats

    def _spec_augment(self, feats):
        """SpecAugment 数据增强"""
        T, F = feats.shape

        # 频域 masking
        for _ in range(self.freq_mask_num):
            f = random.randint(0, self.freq_mask_width)
            f0 = random.randint(0, F - f)
            feats[:, f0:f0 + f] = 0

        # 时域 masking
        for _ in range(self.time_mask_num):
            t = random.randint(0, self.time_mask_width)
            t0 = random.randint(0, T - t)
            feats[t0:t0 + t, :] = 0

        return feats

    def _char_to_ids(self, text):
        """简单字符→ID映射 (fallback)"""
        # 使用 Unicode 码点作为简单的 token ID
        ids = []
        for ch in text:
            cid = ord(ch)
            if 0x4E00 <= cid <= 0x9FFF:  # 中文字符
                ids.append(cid - 0x4E00 + 100)  # 偏移避免与特殊token冲突
            elif 0x0020 <= cid <= 0x007E:  # ASCII
                ids.append(cid + 20000)
            else:
                ids.append(1)  # 未知字符
        return ids


def collate_fn(batch):
    """
    批次整理函数
    
    处理变长数据:
    - feats: 按最大长度padding [B, T_max, 80]
    - tokens: 按最大长度padding [B, U_max]
    - 返回 lengths 用于生成 mask
    """
    feats_list = [item['feats'] for item in batch]
    tokens_list = [item['tokens'] for item in batch]
    dialect_ids = torch.tensor([item['dialect_id'] for item in batch], dtype=torch.long)

    feats_lengths = torch.tensor([f.size(0) for f in feats_list], dtype=torch.long)
    tokens_lengths = torch.tensor([t.size(0) for t in tokens_list], dtype=torch.long)

    # Padding
    feats = pad_sequence(feats_list, batch_first=True, padding_value=0.0)
    tokens = pad_sequence(tokens_list, batch_first=True, padding_value=0)

    return {
        'feats': feats,
        'feats_lengths': feats_lengths,
        'tokens': tokens,
        'tokens_lengths': tokens_lengths,
        'dialect_ids': dialect_ids,
    }


def create_dataloader(data_path, config, dialect_id=0, tokenizer=None,
                      data_format='jsonl', batch_size=None, shuffle=True,
                      num_workers=4):
    """创建 DataLoader"""
    dataset = SparkASRDataset(
        data_path=data_path,
        config=config.get('data', config),
        dialect_id=dialect_id,
        tokenizer=tokenizer,
        data_format=data_format,
    )

    max_frames = config.get('training', config).get('max_frames_in_batch', 12000)

    dataloader = DataLoader(
        dataset,
        batch_size=batch_size if batch_size else None,
        shuffle=shuffle,
        num_workers=num_workers,
        collate_fn=collate_fn,
        pin_memory=True,
        drop_last=True,
    )

    return dataloader


def test_dataset():
    """测试数据集加载"""
    import yaml

    # 创建测试数据
    test_dir = Path("./data/test_dialect")
    test_dir.mkdir(parents=True, exist_ok=True)

    # 创建测试 JSONL
    test_jsonl = test_dir / "test.jsonl"
    with open(test_jsonl, 'w', encoding='utf-8') as f:
        f.write(json.dumps({
            "audio": "./data/test.wav",
            "text": "你好世界",
            "dialect_id": 0
        }, ensure_ascii=False) + "\n")
        f.write(json.dumps({
            "audio": "./data/test.wav",
            "text": "你好世界粤语版",
            "dialect_id": 1
        }, ensure_ascii=False) + "\n")

    # 加载测试
    config = {'sample_rate': 16000, 'frame_length': 25, 'frame_shift': 10, 'n_mels': 80}
    dataset = SparkASRDataset(str(test_jsonl), config, data_format='jsonl')
    print(f"Dataset size: {len(dataset)}")


if __name__ == "__main__":
    test_dataset()
