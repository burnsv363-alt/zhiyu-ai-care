"""
方言分类器 (Dialect Classifier)

辅助任务: 从声学特征预测方言类型。
在多方言 ASR 中，方言分类作为辅助信号，帮助编码器学习方言相关的声学特征。
"""

import torch
import torch.nn as nn
import torch.nn.functional as F


class DialectClassifier(nn.Module):
    """
    方言分类器
    
    从编码器输出中提取全局特征，预测方言类型。
    
    架构: Mean Pooling → MLP → Softmax
    """
    def __init__(self, config):
        super().__init__()
        d_model = config['model']['encoder']['d_model']
        num_dialects = config['model'].get('num_dialects', 8)
        hidden_dim = d_model // 2

        # 注意力池化 (替代简单的 Mean Pooling)
        self.attn_pool = nn.Sequential(
            nn.Linear(d_model, d_model),
            nn.Tanh(),
            nn.Linear(d_model, 1)
        )

        # MLP 分类器
        self.classifier = nn.Sequential(
            nn.Linear(d_model, hidden_dim),
            nn.ReLU(),
            nn.Dropout(0.3),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Dropout(0.3),
            nn.Linear(hidden_dim // 2, num_dialects),
        )

        self.num_dialects = num_dialects

    def forward(self, encoder_out, mask=None):
        """
        Args:
            encoder_out: [B, T, D] 编码器输出
            mask: [B, T] padding mask (1=填充, 可选)
        Returns:
            logits: [B, num_dialects] 方言分类 logits
        """
        # 注意力池化
        attn_weights = self.attn_pool(encoder_out)  # [B, T, 1]
        
        if mask is not None:
            attn_weights = attn_weights.masked_fill(
                mask.unsqueeze(-1) == 1, float('-inf')
            )
        
        attn_weights = F.softmax(attn_weights, dim=1)  # [B, T, 1]

        # 加权聚合
        global_feat = (encoder_out * attn_weights).sum(dim=1)  # [B, D]

        # 分类
        logits = self.classifier(global_feat)

        return logits
