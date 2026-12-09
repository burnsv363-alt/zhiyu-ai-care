"""
双向 Transformer 解码器 (Bidirectional Decoder)

非自回归解码器: 不使用因果掩码，并行一次性输出所有 token。
相比自回归解码器（逐 token 生成），速度提升 10-50 倍。

增强: 方言感知的嵌入层
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
import math


class PositionalEncoding(nn.Module):
    """位置编码"""
    def __init__(self, d_model, max_len=512):
        super().__init__()
        pe = torch.zeros(max_len, d_model)
        position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)
        div_term = torch.exp(torch.arange(0, d_model, 2).float() *
                             (-math.log(10000.0) / d_model))
        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)
        pe = pe.unsqueeze(0)
        self.register_buffer('pe', pe)

    def forward(self, x):
        return x + self.pe[:, :x.size(1), :]


class TransformerDecoderLayer(nn.Module):
    """双向 Transformer 解码器层 (无因果掩码)"""
    def __init__(self, d_model, d_ff, n_head, dropout=0.1):
        super().__init__()
        self.self_attn = nn.MultiheadAttention(d_model, n_head, 
                                               dropout=dropout, batch_first=True)
        self.cross_attn = nn.MultiheadAttention(d_model, n_head, 
                                                dropout=dropout, batch_first=True)
        self.ffn = nn.Sequential(
            nn.Linear(d_model, d_ff),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(d_ff, d_model),
        )
        self.norm1 = nn.LayerNorm(d_model)
        self.norm2 = nn.LayerNorm(d_model)
        self.norm3 = nn.LayerNorm(d_model)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x, memory=None, tgt_mask=None, memory_mask=None):
        """
        Args:
            x: [B, U, d_model] 解码器输入
            memory: [B, T_enc, d_model] 编码器输出 (cross-attention)
            tgt_mask: [U, U] 解码器自注意力 mask (None=双向)
            memory_mask: [B, T_enc] 编码器 mask
        """
        # 自注意力 (双向, 无因果掩码)
        x2 = self.norm1(x)
        x2, _ = self.self_attn(x2, x2, x2, attn_mask=tgt_mask)
        x = x + self.dropout(x2)

        # 交叉注意力 (decoder ↔ encoder)
        if memory is not None:
            x2 = self.norm2(x)
            x2, _ = self.cross_attn(x2, memory, memory, 
                                     key_padding_mask=memory_mask)
            x = x + self.dropout(x2)

        # FFN
        x2 = self.norm3(x)
        x = x + self.dropout(self.ffn(x2))

        return x


class BidirectionalDecoder(nn.Module):
    """
    双向 Transformer 解码器
    
    与标准自回归解码器的关键区别:
    - 无因果掩码 (可同时看左右上下文)
    - 并行输出所有位置的 token 概率分布
    - 推理速度极快 (一次性输出)
    """
    def __init__(self, config):
        super().__init__()
        dec_cfg = config['model']['decoder']
        d_model = dec_cfg['d_model']
        d_ff = dec_cfg['d_ff']
        n_head = dec_cfg['attention_heads']
        num_blocks = dec_cfg['num_blocks']
        dropout = dec_cfg.get('dropout', 0.1)
        vocab_size = config['model']['vocab_size']
        self.num_dialects = config['model'].get('num_dialects', 8)

        # 方言感知的输入投影
        self.input_proj = nn.Linear(d_model, d_model)
        self.dialect_embedding = nn.Embedding(self.num_dialects, d_model)

        # 位置编码
        self.pos_enc = PositionalEncoding(d_model)

        # Transformer 解码器层
        self.layers = nn.ModuleList([
            TransformerDecoderLayer(d_model, d_ff, n_head, dropout)
            for _ in range(num_blocks)
        ])

        # 输出投影
        self.output_proj = nn.Linear(d_model, vocab_size)

        # 最终 LayerNorm
        self.norm = nn.LayerNorm(d_model)

    def forward(self, x, tgt_mask=None, memory=None, memory_mask=None, 
                dialect_ids=None):
        """
        Args:
            x: [B, U, d_model] 解码器输入 (来自 Sampler)
            tgt_mask: [U, U] 解码器自注意力 mask
            memory: [B, T_enc, d_model] 编码器记忆
            memory_mask: [B, T_enc] 编码器 padding mask
            dialect_ids: [B] 方言ID
        Returns:
            logits: [B, U, vocab_size]
        """
        # 输入投影 + 方言嵌入
        x = self.input_proj(x)
        if dialect_ids is not None:
            dialect_emb = self.dialect_embedding(dialect_ids)  # [B, d_model]
            x = x + dialect_emb.unsqueeze(1) * 0.1  # 小声量注入

        # 位置编码
        x = self.pos_enc(x)

        # Transformer 层
        for layer in self.layers:
            x = layer(x, memory, tgt_mask, memory_mask)

        # 输出投影
        x = self.norm(x)
        logits = self.output_proj(x)

        return logits
