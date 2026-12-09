"""
讯飞星火方言语音识别大模型 (Spark ASR Dialect)

完整的非自回归端到端多方言语音识别模型。

架构 (受讯飞星火语音识别大模型启发):
1. Dialect-Aware Conformer Encoder - 方言感知编码器
2. CIF Predictor - 非自回归长度预测
3. Spark Sampler - 声学/语义特征融合
4. Bidirectional Decoder - 并行双向解码
5. Dialect Classifier - 方言分类辅助头

支持的方言:
  粤语(cantonese), 四川话(sichuanese), 闽南话(minnan),
  上海话(shanghainese), 客家话(hakka), 赣语(gan), 
  湘语(xiang), 河南话(henanese), 普通话(mandarin)
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
import yaml
import os

from .encoder import DialectConformerEncoder
from .predictor import CIFPredictor
from .sampler import SparkSampler
from .decoder import BidirectionalDecoder
from .loss import SparkASRLoss
from .dialect_classifier import DialectClassifier


class SparkASRModel(nn.Module):
    """
    讯飞星火方言语音识别模型
    
    数据流:
    音频Fbank → DialectConformerEncoder → CIFPredictor → 
    SparkSampler → BidirectionalDecoder → 并行输出Token序列
                             ↓
                      DialectClassifier → 方言类型
    """
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.vocab_size = config['model']['vocab_size']
        self.d_model = config['model']['encoder']['d_model']
        self.num_dialects = config['model'].get('num_dialects', 8)

        # 子模块
        self.encoder = DialectConformerEncoder(config)
        self.predictor = CIFPredictor(config)
        self.sampler = SparkSampler(config)
        self.decoder = BidirectionalDecoder(config)
        self.dialect_classifier = DialectClassifier(config)

        # Token Embedding (用于 Sampler 训练)
        self.token_embedding = nn.Embedding(
            self.vocab_size, self.d_model, padding_idx=0
        )

        # CTC 头 (可选的辅助训练)
        self.ctc_proj = nn.Linear(self.d_model, self.vocab_size)

        # 损失函数
        self.criterion = SparkASRLoss(config)

        # 初始化权重
        self._init_weights()

    def _init_weights(self):
        """Xavier初始化"""
        for p in self.parameters():
            if p.dim() > 1:
                nn.init.xavier_uniform_(p, gain=0.5)

    def forward(self, feats, feats_lengths, tokens, tokens_lengths,
                dialect_ids=None):
        """
        训练前向传播
        
        Args:
            feats: [B, T, F] Fbank 特征 (80维)
            feats_lengths: [B] 有效帧数
            tokens: [B, U] 目标 token 序列
            tokens_lengths: [B] 有效 token 数
            dialect_ids: [B] 方言ID (0~num_dialects-1)
        Returns:
            total_loss: 标量损失
            loss_detail: dict 各组件详情
            logits: [B, U, V] 输出
            pred_lengths: [B] 预测长度
            dialect_logits: [B, num_dialects] 方言分类
        """
        B = feats.size(0)
        device = feats.device

        if dialect_ids is None:
            dialect_ids = torch.zeros(B, dtype=torch.long, device=device)

        # 1. 生成 mask
        feat_mask = self._make_mask(feats_lengths, feats.size(1), device)
        token_mask = self._make_mask(tokens_lengths, tokens.size(1), device)

        # 2. Dialect-Aware Encoder
        encoder_out, encoder_mask = self.encoder(feats, feat_mask, dialect_ids)

        # 3. CIF Predictor (训练模式)
        acoustic_embeds, pred_lengths, alphas = self.predictor.forward_training(
            encoder_out, encoder_mask, tokens_lengths
        )

        # 4. Spark Sampler (方言感知融合)
        token_emb = self.token_embedding(tokens)
        # 对齐维度
        U_pred = acoustic_embeds.size(1)
        U_target = token_emb.size(1)
        if U_pred > U_target:
            acoustic_embeds = acoustic_embeds[:, :U_target, :]
        elif U_pred < U_target:
            pad_size = U_target - U_pred
            acoustic_embeds = F.pad(acoustic_embeds, (0, 0, 0, pad_size))

        decoder_input = self.sampler(
            acoustic_embeds,
            token_embeddings=token_emb,
            mode='dialect_aware',
            sampling_ratio=1.0,
            dialect_ids=dialect_ids
        )

        # 5. Bidirectional Decoder
        logits = self.decoder(
            decoder_input, 
            memory=encoder_out,
            memory_mask=encoder_mask,
            dialect_ids=dialect_ids
        )

        # 6. Dialect Classification (辅助任务)
        dialect_logits = self.dialect_classifier(encoder_out, encoder_mask)

        # 7. 计算多任务损失
        targets = tokens.clone()
        targets[targets == 0] = -100  # ignore padding

        total_loss, loss_detail = self.criterion(
            logits, targets,
            pred_lengths, tokens_lengths,
            dialect_logits=dialect_logits,
            dialect_labels=dialect_ids,
            encoder_out=encoder_out,
            acoustic_embeds=acoustic_embeds
        )

        return total_loss, loss_detail, logits, pred_lengths, dialect_logits

    @torch.no_grad()
    def recognize(self, feats, feats_lengths=None, dialect_ids=None):
        """
        推理/解码
        
        Args:
            feats: [B, T, F] Fbank 特征
            feats_lengths: [B] 可选，有效帧数
            dialect_ids: [B] 方言ID (可选，不提供则自动检测)
        Returns:
            hyps: [B, U] 预测的 token IDs
            scores: [B] 置信度
            dialect_preds: [B] 预测的方言ID
        """
        B = feats.size(0)
        device = feats.device

        if feats_lengths is None:
            feats_lengths = torch.full((B,), feats.size(1), device=device)

        feat_mask = self._make_mask(feats_lengths, feats.size(1), device)

        # 如果没有提供方言ID，先自动检测
        if dialect_ids is None:
            # 使用一个临时默认值通过编码器
            dialect_ids = torch.zeros(B, dtype=torch.long, device=device)

        # Encoder
        encoder_out, encoder_mask = self.encoder(feats, feat_mask, dialect_ids)

        # 方言自动检测 (如果未提供)
        dialect_logits = self.dialect_classifier(encoder_out, encoder_mask)
        if dialect_ids is None or (dialect_ids == 0).all():
            dialect_ids = dialect_logits.argmax(dim=-1)

        # Predictor (推理模式)
        acoustic_embeds, pred_lengths, alphas = self.predictor(
            encoder_out, encoder_mask
        )

        # Sampler (推理时仅用声学特征)
        decoder_input = self.sampler.forward_inference(acoustic_embeds)

        # Decoder
        logits = self.decoder(
            decoder_input,
            memory=encoder_out,
            memory_mask=encoder_mask,
            dialect_ids=dialect_ids
        )

        # Argmax 解码
        hyps = logits.argmax(dim=-1)  # [B, U]

        # 置信度
        probs = F.softmax(logits, dim=-1)
        scores = probs.max(dim=-1).values.sum(dim=-1) / (pred_lengths + 1e-8)

        return hyps, scores, pred_lengths, dialect_ids

    def _make_mask(self, lengths, max_len, device):
        """生成 padding mask (0=有效, 1=填充)"""
        mask = torch.arange(max_len, device=device).unsqueeze(0) >= \
               lengths.unsqueeze(1)
        return mask.float()

    def load_checkpoint(self, checkpoint_path):
        """加载 checkpoint"""
        checkpoint = torch.load(checkpoint_path, map_location='cpu')
        self.load_state_dict(checkpoint['model_state_dict'])
        return checkpoint.get('epoch', 0), checkpoint.get('loss', None)

    def save_checkpoint(self, checkpoint_path, epoch, optimizer, loss):
        """保存 checkpoint"""
        os.makedirs(os.path.dirname(checkpoint_path), exist_ok=True)
        torch.save({
            'epoch': epoch,
            'model_state_dict': self.state_dict(),
            'optimizer_state_dict': optimizer.state_dict(),
            'loss': loss,
        }, checkpoint_path)

    @classmethod
    def from_config(cls, config_path):
        """从配置文件加载模型"""
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        return cls(config)

    def get_num_params(self):
        """获取参数量"""
        return sum(p.numel() for p in self.parameters())

    def get_trainable_params(self):
        """获取可训练参数量"""
        return sum(p.numel() for p in self.parameters() if p.requires_grad)
