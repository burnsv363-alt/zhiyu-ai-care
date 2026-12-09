"""
讯飞星火方言编码器 (Dialect-Aware Conformer Encoder)

核心创新:
1. 方言嵌入 (Dialect Embedding) - 将方言ID映射为可学习的嵌入向量，注入编码器
2. 方言自适应层归一化 (Dialect-Adaptive LayerNorm) - 不同方言使用不同归一化参数
3. Conformer 架构 - 结合 CNN + Self-Attention 的混合编码器

参考: 讯飞星火语音识别大模型架构 + Paraformer Conformer Encoder
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
import math


class Swish(nn.Module):
    """Swish 激活函数"""
    def forward(self, x):
        return x * torch.sigmoid(x)


class LayerNorm(nn.Module):
    """标准 LayerNorm"""
    def __init__(self, d_model, eps=1e-5):
        super().__init__()
        self.norm = nn.LayerNorm(d_model, eps=eps)

    def forward(self, x):
        return self.norm(x)


class DialectAdaptiveLayerNorm(nn.Module):
    """
    方言自适应层归一化 (DALN)
    
    不同方言有不同的声学特征分布，
    通过方言相关的可学习缩放/偏移参数来适配。
    """
    def __init__(self, d_model, num_dialects, eps=1e-5):
        super().__init__()
        self.num_dialects = num_dialects
        # 每种方言有自己的 scale 和 bias
        self.dialect_scale = nn.Parameter(torch.ones(num_dialects, d_model))
        self.dialect_bias = nn.Parameter(torch.zeros(num_dialects, d_model))
        # 共享的基础归一化
        self.shared_scale = nn.Parameter(torch.ones(d_model))
        self.shared_bias = nn.Parameter(torch.zeros(d_model))
        self.eps = eps

    def forward(self, x, dialect_ids):
        """
        Args:
            x: [B, T, D]
            dialect_ids: [B] 方言ID (0 ~ num_dialects-1)
        """
        # 标准归一化
        mean = x.mean(dim=-1, keepdim=True)
        var = x.var(dim=-1, keepdim=True, unbiased=False)
        x_norm = (x - mean) / torch.sqrt(var + self.eps)

        # 方言自适应缩放
        dialect_scale = self.dialect_scale[dialect_ids]  # [B, D]
        dialect_bias = self.dialect_bias[dialect_ids]    # [B, D]

        scale = self.shared_scale + dialect_scale
        bias = self.shared_bias + dialect_bias

        return x_norm * scale.unsqueeze(1) + bias.unsqueeze(1)


class PositionalEncoding(nn.Module):
    """正弦位置编码"""
    def __init__(self, d_model, max_len=5000):
        super().__init__()
        pe = torch.zeros(max_len, d_model)
        position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)
        div_term = torch.exp(torch.arange(0, d_model, 2).float() *
                             (-math.log(10000.0) / d_model))
        pe[:, 0::2] = torch.sin(position * div_term)
        pe[:, 1::2] = torch.cos(position * div_term)
        pe = pe.unsqueeze(0)
        self.register_buffer('pe', pe)

    def forward(self, x, offset=0):
        return x + self.pe[:, offset:offset + x.size(1), :]


class MultiHeadSelfAttention(nn.Module):
    """多头自注意力"""
    def __init__(self, d_model, n_head, dropout=0.1):
        super().__init__()
        assert d_model % n_head == 0
        self.d_model = d_model
        self.n_head = n_head
        self.d_k = d_model // n_head
        self.w_qkv = nn.Linear(d_model, d_model * 3)
        self.w_out = nn.Linear(d_model, d_model)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x, key_padding_mask=None):
        B, T, D = x.shape
        qkv = self.w_qkv(x)
        q, k, v = qkv.chunk(3, dim=-1)

        q = q.view(B, -1, self.n_head, self.d_k).transpose(1, 2)
        k = k.view(B, -1, self.n_head, self.d_k).transpose(1, 2)
        v = v.view(B, -1, self.n_head, self.d_k).transpose(1, 2)

        scores = torch.matmul(q, k.transpose(-2, -1)) / math.sqrt(self.d_k)

        if key_padding_mask is not None:
            kpm = key_padding_mask.unsqueeze(1).unsqueeze(2)
            scores = scores.masked_fill(kpm == 1, float('-inf'))

        attn = F.softmax(scores, dim=-1)
        attn = self.dropout(attn)

        out = torch.matmul(attn, v)
        out = out.transpose(1, 2).contiguous().view(B, -1, D)
        out = self.w_out(out)
        return out


class ConvModule(nn.Module):
    """Conformer 卷积模块: Pointwise → GLU → Depthwise Conv → BN → Swish → Pointwise"""
    def __init__(self, d_model, kernel_size=15, dropout=0.1):
        super().__init__()
        self.pointwise1 = nn.Conv1d(d_model, 2 * d_model, kernel_size=1)
        self.depthwise = nn.Conv1d(d_model, d_model, kernel_size,
                                   padding=(kernel_size - 1) // 2,
                                   groups=d_model)
        self.bn = nn.BatchNorm1d(d_model)
        self.pointwise2 = nn.Conv1d(d_model, d_model, kernel_size=1)
        self.activation = Swish()
        self.dropout = nn.Dropout(dropout)

    def forward(self, x):
        x = x.transpose(1, 2)  # [B, D, T]
        x = self.pointwise1(x)
        x = F.glu(x, dim=1)
        x = self.depthwise(x)
        x = self.activation(self.bn(x))
        x = self.pointwise2(x)
        x = self.dropout(x)
        return x.transpose(1, 2)  # [B, T, D]


class FeedForwardModule(nn.Module):
    """FFN: Linear → Swish → Dropout → Linear"""
    def __init__(self, d_model, d_ff, dropout=0.1):
        super().__init__()
        self.linear1 = nn.Linear(d_model, d_ff)
        self.activation = Swish()
        self.dropout = nn.Dropout(dropout)
        self.linear2 = nn.Linear(d_ff, d_model)

    def forward(self, x):
        return self.linear2(self.dropout(self.activation(self.linear1(x))))


class DialectConformerBlock(nn.Module):
    """
    方言感知 Conformer Block (Macaron 风格)
    
    与标准 ConformerBlock 的区别:
    - 使用 DialectAdaptiveLayerNorm 替代标准 LayerNorm
    - 接收 dialect_ids 进行方言自适应
    """
    def __init__(self, d_model, d_ff, n_head, num_dialects,
                 kernel_size=15, dropout=0.1, use_daln=True):
        super().__init__()
        self.use_daln = use_daln

        if use_daln:
            self.norm_ff1 = DialectAdaptiveLayerNorm(d_model, num_dialects)
            self.norm_attn = DialectAdaptiveLayerNorm(d_model, num_dialects)
            self.norm_conv = DialectAdaptiveLayerNorm(d_model, num_dialects)
            self.norm_ff2 = DialectAdaptiveLayerNorm(d_model, num_dialects)
            self.norm_final = DialectAdaptiveLayerNorm(d_model, num_dialects)
        else:
            self.norm_ff1 = LayerNorm(d_model)
            self.norm_attn = LayerNorm(d_model)
            self.norm_conv = LayerNorm(d_model)
            self.norm_ff2 = LayerNorm(d_model)
            self.norm_final = LayerNorm(d_model)

        self.ff1 = FeedForwardModule(d_model, d_ff, dropout)
        self.attn = MultiHeadSelfAttention(d_model, n_head, dropout)
        self.conv = ConvModule(d_model, kernel_size, dropout)
        self.ff2 = FeedForwardModule(d_model, d_ff, dropout)

    def forward(self, x, mask=None, dialect_ids=None):
        # ½ FFN (Macaron 前半)
        if self.use_daln:
            x = x + 0.5 * self.ff1(self.norm_ff1(x, dialect_ids))
        else:
            x = x + 0.5 * self.ff1(self.norm_ff1(x))

        # Multi-Head Self-Attention
        attn_input = self.norm_attn(x, dialect_ids) if self.use_daln else self.norm_attn(x)
        x = x + self.attn(attn_input, mask)

        # Conv Module
        conv_input = self.norm_conv(x, dialect_ids) if self.use_daln else self.norm_conv(x)
        x = x + self.conv(conv_input)

        # ½ FFN (Macaron 后半)
        if self.use_daln:
            x = x + 0.5 * self.ff2(self.norm_ff2(x, dialect_ids))
            out = self.norm_final(x, dialect_ids)
        else:
            x = x + 0.5 * self.ff2(self.norm_ff2(x))
            out = self.norm_final(x)

        return out


class DialectConformerEncoder(nn.Module):
    """
    方言感知 Conformer 编码器
    
    数据流:
    Fbank特征 [B, T, 80] → Conv2D下采样 → 线性投影 → 
    方言嵌入注入 → 位置编码 → N×DialectConformerBlock → 输出
    """
    def __init__(self, config):
        super().__init__()
        enc_cfg = config['model']['encoder']
        d_model = enc_cfg['d_model']
        input_dim = enc_cfg['input_dim']
        self.num_dialects = config['model'].get('num_dialects', 8)

        # Conv2D 下采样层 (4x)
        subsample_cfg = enc_cfg['subsample']
        convs = []
        in_channels = 1
        for subsample in subsample_cfg:
            convs.append(
                nn.Sequential(
                    nn.Conv2d(in_channels, d_model, subsample['kernel'],
                              stride=subsample['stride'],
                              padding=subsample['padding'],
                              bias=False),
                    nn.BatchNorm2d(d_model),
                    nn.ReLU()
                )
            )
            in_channels = d_model
        self.subsample = nn.Sequential(*convs)

        # 计算下采样因子
        subsample_factor = 1
        for s in subsample_cfg:
            subsample_factor *= s['stride']
        self.subsample_factor = subsample_factor
        self.after_n_mels = input_dim // subsample_factor

        # 线性投影
        self.linear = nn.Linear(d_model * self.after_n_mels, d_model)

        # 方言嵌入层 (Dialect Embedding)
        # 将方言ID映射到与encoder输出相同的维度
        self.dialect_embedding = nn.Embedding(self.num_dialects, d_model)
        nn.init.normal_(self.dialect_embedding.weight, mean=0, std=0.02)

        # 方言嵌入门控 (控制注入强度)
        self.dialect_gate = nn.Sequential(
            nn.Linear(d_model, d_model),
            nn.Sigmoid()
        )

        # 位置编码
        self.pos_enc = PositionalEncoding(d_model)

        # Conformer Blocks
        self.num_blocks = enc_cfg['num_blocks']
        use_daln = enc_cfg.get('use_daln', True)
        self.blocks = nn.ModuleList([
            DialectConformerBlock(
                d_model=d_model,
                d_ff=enc_cfg['d_ff'],
                n_head=enc_cfg['attention_heads'],
                num_dialects=self.num_dialects,
                kernel_size=enc_cfg['kernel_size'],
                dropout=enc_cfg['dropout'],
                use_daln=use_daln
            ) for _ in range(self.num_blocks)
        ])

        self.output_dim = d_model

    def forward(self, x, mask=None, dialect_ids=None):
        """
        Args:
            x: [B, T, input_dim] Fbank 特征
            mask: [B, T] padding mask (1=填充)
            dialect_ids: [B] 方言ID (0 ~ num_dialects-1)
        Returns:
            encoder_out: [B, T', d_model]
            encoder_mask: [B, T'] or None
        """
        B, T, _ = x.shape

        if dialect_ids is None:
            dialect_ids = torch.zeros(B, dtype=torch.long, device=x.device)

        # Conv2D 下采样
        x = x.unsqueeze(1)  # [B, 1, T, F]
        x = self.subsample(x)  # [B, D, T', F']
        x = x.transpose(1, 2).contiguous()  # [B, T', D, F']
        _, T_sub, D_sub, F_sub = x.shape
        x = x.view(B, T_sub, -1)  # [B, T', D*F']
        x = self.linear(x)  # [B, T', d_model]

        # 方言嵌入注入 (Dialect Embedding Injection)
        dialect_emb = self.dialect_embedding(dialect_ids)  # [B, d_model]
        gate = self.dialect_gate(dialect_emb)  # [B, d_model]
        # 通过门控机制将方言信息注入到声学特征中
        x = x + gate.unsqueeze(1) * dialect_emb.unsqueeze(1)

        # 更新 mask
        if mask is not None:
            mask = mask[:, ::self.subsample_factor]
            if mask.size(1) < T_sub:
                pad = torch.ones(B, T_sub - mask.size(1),
                                 dtype=mask.dtype, device=mask.device)
                mask = torch.cat([mask, pad], dim=1)

        # 位置编码
        x = self.pos_enc(x)

        # Conformer Blocks (带方言自适应)
        for block in self.blocks:
            x = block(x, mask, dialect_ids)

        return x, mask
