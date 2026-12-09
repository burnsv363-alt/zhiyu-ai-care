"""
CIF (Continuous Integrate-and-Fire) Predictor

非自回归解码的核心组件: 预测每个 token 的声学帧边界，
将变长的编码器输出压缩为固定数量的声学向量。

这是 Paraformer 架构的关键创新，Spark ASR 沿用此设计。
"""

import torch
import torch.nn as nn


class CIFPredictor(nn.Module):
    """
    CIF Predictor
    
    功能:
    1. 为每一帧声学特征预测一个权重 (0~1)
    2. 使用累积-点火机制确定 token 位置
    3. 将 T 帧声学特征聚合为 U 个声学向量 (U ≈ token数量)
    """
    def __init__(self, config):
        super().__init__()
        pred_cfg = config['model']['predictor']
        d_model = config['model']['encoder']['d_model']
        hidden_dim = pred_cfg['hidden_dim']
        num_layers = pred_cfg['num_layers']
        dropout = pred_cfg.get('dropout', 0.1)

        layers = [
            nn.Linear(d_model, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
        ]
        for _ in range(num_layers - 1):
            layers += [nn.Linear(hidden_dim, hidden_dim), nn.ReLU(), nn.Dropout(dropout)]
        layers.append(nn.Linear(hidden_dim, 1))
        self.weight_proj = nn.Sequential(*layers)

    def forward(self, encoder_out, mask=None, target_num=None, threshold=1.0):
        """
        推理模式: 使用 sigmoid 权重估算 token 数量
        
        Args:
            encoder_out: [B, T, D]
            mask: [B, T] padding mask
            target_num: 未使用 (兼容接口)
            threshold: 累积阈值
        Returns:
            acoustic_embeds: [B, U, D]
            token_num: [B]
            alphas: [B, T] 权重
        """
        B, T, D = encoder_out.shape
        alpha = torch.sigmoid(self.weight_proj(encoder_out))
        if mask is not None:
            alpha = alpha * (1 - mask.unsqueeze(-1).float())

        acoustic_embeds, token_num = self._cif_forward(
            encoder_out, alpha.squeeze(-1), threshold
        )
        return acoustic_embeds, token_num, alpha.squeeze(-1)

    def forward_training(self, encoder_out, encoder_mask, target_lengths, threshold=1.0):
        """
        训练模式: 用目标长度指导 CIF 累积
        
        Args:
            encoder_out: [B, T, D]
            encoder_mask: [B, T] padding mask
            target_lengths: [B] 目标 token 长度
            threshold: 累积阈值
        Returns:
            acoustic_embeds: [B, U, D]
            pred_lengths: [B]
            normalized_weights: [B, T]
        """
        B, T, D = encoder_out.shape

        # 计算权重并归一化
        weights = torch.sigmoid(self.weight_proj(encoder_out)).squeeze(-1)  # [B, T]
        if encoder_mask is not None:
            weights = weights * (1 - encoder_mask.float())

        # 安全归一化
        weights_sum = weights.sum(dim=1, keepdim=True).clamp(min=1e-6)
        target_float = target_lengths.float().unsqueeze(1)

        # 归一化到目标长度
        normalized_weights = weights * (target_float / weights_sum)

        # 用 cumsum 找到每个 token 的位置
        cum_weights = torch.cumsum(normalized_weights, dim=1)  # [B, T]

        # 构造 U 个 slot (U = max target length)
        U = int(target_lengths.max().item())
        device = encoder_out.device

        u_idx = torch.arange(U, device=device).float()
        cum_left = cum_weights.unsqueeze(1) - normalized_weights.unsqueeze(1)
        cum_right = cum_weights.unsqueeze(1)

        left = u_idx.unsqueeze(0).unsqueeze(-1)
        right = left + 1

        # 重叠分配: 每帧按覆盖比例贡献给各 slot
        contrib = torch.clamp(cum_right, max=right) - \
                  torch.clamp(cum_left, max=right)
        contrib = contrib - torch.clamp(cum_left - left, min=0)
        contrib = torch.clamp(contrib, min=0).unsqueeze(-1)  # [B, U, T, 1]

        # 加权聚合
        encoder_out_expanded = encoder_out.unsqueeze(1)  # [B, 1, T, D]
        weighted = contrib * encoder_out_expanded
        acoustic_embeds = weighted.sum(dim=2)  # [B, U, D]

        # 处理无权重 slot
        slot_weights = contrib.squeeze(-1).sum(dim=2)  # [B, U]
        slot_mask = (slot_weights > 1e-6).float().unsqueeze(-1)
        acoustic_embeds = acoustic_embeds * slot_mask

        pred_lengths = normalized_weights.sum(dim=1)  # [B]

        return acoustic_embeds, pred_lengths, normalized_weights

    def _cif_forward(self, encoder_out, alphas, threshold=1.0):
        """
        推理时的 CIF 前向
        
        Args:
            encoder_out: [B, T, D]
            alphas: [B, T] 每帧权重
            threshold: 累积阈值
        Returns:
            acoustic_embeds: [B, U, D]
            token_num: [B] 整数 token 数量
        """
        B, T, D = encoder_out.shape
        device = encoder_out.device

        total_weight = alphas.sum(dim=1)
        token_num = torch.round(total_weight / threshold).int().clamp(min=1)
        max_len = token_num.max().item()
        U = max(1, max_len)

        cum_weights = torch.cumsum(alphas, dim=1)

        u_idx = torch.arange(U, device=device).float()

        cum_left = cum_weights.unsqueeze(1) - alphas.unsqueeze(1)
        cum_right = cum_weights.unsqueeze(1)

        left = u_idx.unsqueeze(0).unsqueeze(-1) * threshold
        right = left + threshold

        contrib = torch.clamp(cum_right, max=right) - \
                  torch.clamp(cum_left, max=right)
        contrib = contrib - torch.clamp(cum_left - left, min=0)
        contrib = torch.clamp(contrib, min=0).unsqueeze(-1)

        encoder_out_expanded = encoder_out.unsqueeze(1)
        weighted = contrib * encoder_out_expanded
        acoustic_embeds = weighted.sum(dim=2)

        slot_weights = contrib.squeeze(-1).sum(dim=2)
        slot_mask = (slot_weights > 1e-6).float().unsqueeze(-1)
        acoustic_embeds = acoustic_embeds * slot_mask

        return acoustic_embeds, token_num.float()
