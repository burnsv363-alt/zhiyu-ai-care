"""
Spark Sampler - 声学/语义特征融合

在非自回归解码中，Sampler 负责将声学特征和语义特征融合:
- 训练时: 混合声学向量 + GT Token Embedding (teacher forcing)
- 推理时: 仅使用声学向量

增强: 添加方言感知的特征调制
"""

import torch
import torch.nn as nn


class SparkSampler(nn.Module):
    """
    Spark 采样器
    
    支持三种模式:
    - acoustic: 仅声学特征 (推理)
    - interpolate: 声学 + 语义插值 (训练，带 teacher forcing)
    - dialect_aware: 方言感知融合，根据方言类型调整融合权重
    """
    def __init__(self, config):
        super().__init__()
        d_model = config['model']['encoder']['d_model']
        self.num_dialects = config['model'].get('num_dialects', 8)
        
        # 方言感知的融合权重预测 (Dialect-Aware Gate)
        self.dialect_gate = nn.Sequential(
            nn.Embedding(self.num_dialects, d_model),
            nn.Linear(d_model, 2),  # 2个权重: [w_acoustic, w_semantic]
            nn.Softmax(dim=-1)
        )
        
        # 特征调制层
        self.acoustic_modulate = nn.Linear(d_model, d_model)
        self.semantic_modulate = nn.Linear(d_model, d_model)

        # Dropout
        self.dropout = nn.Dropout(0.1)

    def forward(self, acoustic_embeds, token_embeddings=None, 
                mode='acoustic', sampling_ratio=1.0, dialect_ids=None):
        """
        Args:
            acoustic_embeds: [B, U, d_model] 声学向量
            token_embeddings: [B, U, d_model] GT token embedding (仅训练时)
            mode: 'acoustic' | 'interpolate' | 'dialect_aware'
            sampling_ratio: 插值系数 (声学 vs 语义的比例)
            dialect_ids: [B] 方言ID (用于 dialect_aware 模式)
        Returns:
            fused: [B, U, d_model]
        """
        if mode == 'acoustic' or token_embeddings is None:
            # 纯推理模式
            return self.acoustic_modulate(acoustic_embeds)

        elif mode == 'interpolate':
            # 训练插值模式
            acoustic_part = self.acoustic_modulate(acoustic_embeds)
            semantic_part = self.semantic_modulate(token_embeddings)
            fused = (1 - sampling_ratio) * acoustic_part + \
                    sampling_ratio * semantic_part
            return self.dropout(fused)

        elif mode == 'dialect_aware':
            # 方言感知融合
            if dialect_ids is None:
                dialect_ids = torch.zeros(acoustic_embeds.size(0), 
                                         dtype=torch.long, device=acoustic_embeds.device)
            
            # 方言特定的融合权重
            dialect_weights = self.dialect_gate(dialect_ids)  # [B, 2]
            w_acoustic = dialect_weights[:, 0:1].unsqueeze(-1)  # [B, 1, 1]
            w_semantic = dialect_weights[:, 1:2].unsqueeze(-1)  # [B, 1, 1]

            acoustic_part = self.acoustic_modulate(acoustic_embeds)
            semantic_part = self.semantic_modulate(token_embeddings)

            fused = w_acoustic * acoustic_part + w_semantic * semantic_part
            return self.dropout(fused)

        else:
            raise ValueError(f"Unknown mode: {mode}")

    def forward_inference(self, acoustic_embeds):
        """推理专用 (纯声学)"""
        return self.forward(acoustic_embeds, mode='acoustic')
