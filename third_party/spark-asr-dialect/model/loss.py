"""
Spark ASR 组合损失函数

多任务学习:
1. CE Loss (交叉熵) - 主ASR任务，带标签平滑
2. MAE Loss (平均绝对误差) - 长度预测
3. MWER Loss (最小词错误率) - 判别训练
4. Dialect Classification Loss - 方言分类辅助任务
"""

import torch
import torch.nn as nn
import torch.nn.functional as F


class SparkASRLoss(nn.Module):
    """
    讯飞星火 ASR 多任务损失
    
    Total Loss = w_ce * CE + w_mae * MAE + w_mwer * MWER + w_dialect * Dialect_CLS
    """
    def __init__(self, config):
        super().__init__()
        nar_cfg = config['model'].get('nar', {})
        self.vocab_size = config['model']['vocab_size']
        self.blank_id = config['model'].get('blank_id', 0)
        
        # 各组件权重
        self.w_ce = nar_cfg.get('ce_weight', 1.0)
        self.w_mae = nar_cfg.get('mae_weight', 1.0)
        self.w_mwer = nar_cfg.get('mwer_weight', 0.3)
        self.w_dialect = nar_cfg.get('dialect_weight', 0.3)
        
        # 标签平滑
        self.label_smoothing = nar_cfg.get('label_smoothing', 0.1)
        
        # MWER 参数
        self.negative_samples = nar_cfg.get('negative_samples', 4)
        
        # 方言分类损失
        self.dialect_ce = nn.CrossEntropyLoss()

    def forward(self, logits, targets, pred_lengths, target_lengths,
                dialect_logits=None, dialect_labels=None,
                encoder_out=None, acoustic_embeds=None):
        """
        Args:
            logits: [B, U, V] 解码器输出
            targets: [B, U] 目标 token IDs (-100 for padding)
            pred_lengths: [B] 预测的 token 长度
            target_lengths: [B] 真实的 token 长度
            dialect_logits: [B, num_dialects] 方言分类输出 (可选)
            dialect_labels: [B] 方言标签 (可选)
            encoder_out: [B, T, D] 编码器输出 (MWER用)
            acoustic_embeds: [B, U, D] 声学嵌入 (MWER用)
        Returns:
            total_loss: 标量
            loss_detail: dict 各组件详情
        """
        device = logits.device
        loss_detail = {}

        # 1. CE Loss (交叉熵 + 标签平滑)
        ce_loss = self._ce_loss(logits, targets)
        loss_detail['ce_loss'] = ce_loss.item()

        # 2. MAE Loss (长度预测)
        mae_loss = self._mae_loss(pred_lengths, target_lengths)
        loss_detail['mae_loss'] = mae_loss.item()

        # 3. MWER Loss (可选)
        mwer_loss = torch.tensor(0.0, device=device)
        if self.w_mwer > 0 and encoder_out is not None and acoustic_embeds is not None:
            if targets.dim() == 2 and targets.size(0) > 0:
                mwer_loss = self._mwer_loss(
                    logits.detach(), targets,
                    encoder_out, acoustic_embeds
                )
                loss_detail['mwer_loss'] = mwer_loss.item()
            else:
                loss_detail['mwer_loss'] = 0.0

        # 4. Dialect Classification Loss
        dialect_loss = torch.tensor(0.0, device=device)
        if dialect_logits is not None and dialect_labels is not None:
            dialect_loss = self.dialect_ce(dialect_logits, dialect_labels)
            loss_detail['dialect_loss'] = dialect_loss.item()

        # 总损失
        total_loss = (self.w_ce * ce_loss + 
                      self.w_mae * mae_loss + 
                      self.w_mwer * mwer_loss + 
                      self.w_dialect * dialect_loss)
        loss_detail['total_loss'] = total_loss.item()

        return total_loss, loss_detail

    def _ce_loss(self, logits, targets):
        """
        交叉熵损失 (带标签平滑)
        
        Args:
            logits: [B, U, V]
            targets: [B, U]
        """
        B, U_pred, V = logits.shape
        U = targets.size(1)
        min_U = min(U_pred, U)
        
        logits_aligned = logits[:, :min_U, :].contiguous()
        targets_aligned = targets[:, :min_U].contiguous()
        
        # 标签平滑: 将 one-hot 转化为平滑分布
        smooth_targets = torch.full_like(
            logits_aligned, 
            self.label_smoothing / (V - 1)
        )
        # 对非填充位置使用标签平滑
        valid_mask = (targets_aligned != -100)
        targets_flat = targets_aligned[valid_mask]
        smooth_targets_flat = smooth_targets[valid_mask]
        smooth_targets_flat.scatter_(1, targets_flat.unsqueeze(1), 
                                      1.0 - self.label_smoothing)
        
        log_probs = F.log_softmax(logits_aligned[valid_mask], dim=-1)
        ce = -(smooth_targets_flat * log_probs).sum(dim=-1).mean()
        
        return ce

    def _mae_loss(self, pred_lengths, target_lengths):
        """长度预测 MAE Loss"""
        return F.l1_loss(pred_lengths, target_lengths.float())

    def _mwer_loss(self, logits, targets, encoder_out, acoustic_embeds):
        """
        最小词错误率损失 (Minimum Word Error Rate)
        
        使用负采样策略: 对于每个正确序列，采样 K 个负例序列，
        最大化正确序列与负例序列之间的margin。
        """
        B = logits.size(0)
        device = logits.device
        
        # 降采样编码器输出以匹配声学嵌入维度
        if encoder_out.size(1) > acoustic_embeds.size(1):
            stride = encoder_out.size(1) // acoustic_embeds.size(1)
            encoder_out_sub = encoder_out[:, ::stride, :]
            if encoder_out_sub.size(1) > acoustic_embeds.size(1):
                encoder_out_sub = encoder_out_sub[:, :acoustic_embeds.size(1), :]
        else:
            encoder_out_sub = encoder_out

        # 计算正例分数: acoustic_embeds 与 encoder_out 的余弦相似度
        pos_score = F.cosine_similarity(
            acoustic_embeds.mean(dim=1), 
            encoder_out_sub.mean(dim=1), 
            dim=-1
        )  # [B]

        # 负采样: 打乱 batch 内的 acoustic_embeds
        neg_indices = torch.randint(0, B, (B,), device=device)
        neg_score = F.cosine_similarity(
            acoustic_embeds[neg_indices].mean(dim=1),
            encoder_out_sub.mean(dim=1),
            dim=-1
        )  # [B]

        # Margin ranking loss
        mwer = F.relu(0.1 - pos_score + neg_score).mean()
        
        return mwer
