"""
Spark ASR Dialect - 训练脚本

支持:
- 单GPU/多GPU 分布式训练
- 混合精度训练 (AMP)
- 多方言联合训练
- TensorBoard 可视化
- Checkpoint 自动保存
"""

import os
import sys
import argparse
import time
import yaml
import torch
import torch.nn as nn
from torch.cuda.amp import GradScaler, autocast
from torch.utils.tensorboard import SummaryWriter
from pathlib import Path
from tqdm import tqdm

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from model import SparkASRModel
from data.dataset import SparkASRDataset, collate_fn
from data.dialect_labels import DIALECT_ID_TO_NAME
from torch.utils.data import DataLoader, ConcatDataset


def parse_args():
    parser = argparse.ArgumentParser(description="训练 Spark ASR Dialect 模型")
    parser.add_argument('--model_config', type=str, default='config/model_config.yaml',
                        help='模型配置文件')
    parser.add_argument('--train_config', type=str, default='config/train_config.yaml',
                        help='训练配置文件')
    parser.add_argument('--train_data', type=str, required=True,
                        help='训练数据 JSONL 文件')
    parser.add_argument('--val_data', type=str, default=None,
                        help='验证数据 JSONL 文件')
    parser.add_argument('--output_dir', type=str, default='./exp/spark_asr',
                        help='输出目录')
    parser.add_argument('--resume', type=str, default=None,
                        help='从 checkpoint 恢复训练')
    parser.add_argument('--device', type=str, default='cuda',
                        help='训练设备 (cuda/cpu)')
    parser.add_argument('--num_workers', type=int, default=4,
                        help='数据加载线程数')
    return parser.parse_args()


def load_config(model_config_path, train_config_path):
    """加载配置"""
    with open(model_config_path, 'r', encoding='utf-8') as f:
        model_cfg = yaml.safe_load(f)
    with open(train_config_path, 'r', encoding='utf-8') as f:
        train_cfg = yaml.safe_load(f)
    # 合并配置
    config = {**model_cfg, **train_cfg}
    return config


def train_epoch(model, dataloader, optimizer, scaler, device, 
                epoch, writer, config):
    """训练一个 epoch"""
    model.train()
    total_loss = 0.0
    total_ce = 0.0
    total_mae = 0.0
    total_dialect = 0.0
    
    train_cfg = config['training']
    log_interval = train_cfg.get('log_interval', 100)
    use_amp = train_cfg.get('use_amp', True)
    grad_accum = train_cfg.get('gradient_accumulation_steps', 1)
    
    pbar = tqdm(dataloader, desc=f"Epoch {epoch}")
    optimizer.zero_grad()
    
    for step, batch in enumerate(pbar):
        # 移至设备
        feats = batch['feats'].to(device)
        feats_lengths = batch['feats_lengths'].to(device)
        tokens = batch['tokens'].to(device)
        tokens_lengths = batch['tokens_lengths'].to(device)
        dialect_ids = batch['dialect_ids'].to(device)
        
        # 前向传播
        if use_amp and device == 'cuda':
            with autocast():
                total, detail, logits, pred_lengths, dialect_logits = model(
                    feats, feats_lengths, tokens, tokens_lengths, dialect_ids
                )
                loss = total / grad_accum
            scaler.scale(loss).backward()
        else:
            total, detail, logits, pred_lengths, dialect_logits = model(
                feats, feats_lengths, tokens, tokens_lengths, dialect_ids
            )
            loss = total / grad_accum
            loss.backward()
        
        # 梯度累积
        if (step + 1) % grad_accum == 0:
            if use_amp and device == 'cuda':
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 
                                               train_cfg.get('gradient_clip', 5.0))
                scaler.step(optimizer)
                scaler.update()
            else:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 
                                               train_cfg.get('gradient_clip', 5.0))
                optimizer.step()
            optimizer.zero_grad()
        
        # 记录损失
        total_loss += total.item()
        total_ce += detail.get('ce_loss', 0)
        total_mae += detail.get('mae_loss', 0)
        total_dialect += detail.get('dialect_loss', 0)
        
        # 更新进度条
        pbar.set_postfix({
            'loss': f"{total.item():.4f}",
            'ce': f"{detail.get('ce_loss', 0):.4f}",
        })
        
        # TensorBoard
        global_step = epoch * len(dataloader) + step
        if step % log_interval == 0:
            writer.add_scalar('train/total_loss', total.item(), global_step)
            writer.add_scalar('train/ce_loss', detail.get('ce_loss', 0), global_step)
            writer.add_scalar('train/mae_loss', detail.get('mae_loss', 0), global_step)
            writer.add_scalar('train/dialect_loss', detail.get('dialect_loss', 0), global_step)
    
    n = len(dataloader)
    return {
        'total_loss': total_loss / n,
        'ce_loss': total_ce / n,
        'mae_loss': total_mae / n,
        'dialect_loss': total_dialect / n,
    }


def validate(model, dataloader, device):
    """验证"""
    model.eval()
    total_loss = 0.0
    
    with torch.no_grad():
        for batch in tqdm(dataloader, desc="Validating"):
            feats = batch['feats'].to(device)
            feats_lengths = batch['feats_lengths'].to(device)
            tokens = batch['tokens'].to(device)
            tokens_lengths = batch['tokens_lengths'].to(device)
            dialect_ids = batch['dialect_ids'].to(device)
            
            total, detail, _, _, _ = model(
                feats, feats_lengths, tokens, tokens_lengths, dialect_ids
            )
            total_loss += total.item()
    
    return total_loss / len(dataloader)


def main():
    args = parse_args()
    
    # 加载配置
    config = load_config(args.model_config, args.train_config)
    print(f"[INFO] 模型配置: {args.model_config}")
    print(f"[INFO] 训练配置: {args.train_config}")
    print(f"[INFO] 方言数量: {config['model']['num_dialects']}")
    print(f"[INFO] 词表大小: {config['model']['vocab_size']}")
    
    # 创建输出目录
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # 设备
    device = torch.device(args.device if torch.cuda.is_available() else 'cpu')
    print(f"[INFO] 使用设备: {device}")
    
    # 创建模型
    model = SparkASRModel(config).to(device)
    n_params = sum(p.numel() for p in model.parameters())
    print(f"[INFO] 模型参数量: {n_params:,} (~{n_params/1e6:.1f}M)")
    
    # 加载 checkpoint
    start_epoch = 0
    if args.resume:
        print(f"[INFO] 从 {args.resume} 恢复训练")
        start_epoch, prev_loss = model.load_checkpoint(args.resume)
    
    # 数据加载器
    train_cfg = config['training']
    data_cfg = config.get('data', {})
    
    train_dataset = SparkASRDataset(
        data_path=args.train_data,
        config=data_cfg,
        data_format='jsonl',
    )
    train_loader = DataLoader(
        train_dataset,
        batch_size=None,  # dynamic batching
        shuffle=True,
        num_workers=args.num_workers,
        collate_fn=collate_fn,
        pin_memory=True,
    )
    print(f"[INFO] 训练数据: {len(train_dataset)} 条")
    
    val_loader = None
    if args.val_data and Path(args.val_data).exists():
        val_dataset = SparkASRDataset(
            data_path=args.val_data,
            config=data_cfg,
            data_format='jsonl',
        )
        val_loader = DataLoader(
            val_dataset,
            batch_size=None,
            shuffle=False,
            num_workers=args.num_workers,
            collate_fn=collate_fn,
            pin_memory=True,
        )
        print(f"[INFO] 验证数据: {len(val_dataset)} 条")
    
    # 优化器
    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=train_cfg['learning_rate'],
        weight_decay=train_cfg.get('weight_decay', 1e-6),
        betas=train_cfg.get('betas', [0.9, 0.98]),
    )
    
    # 学习率调度器
    num_epochs = train_cfg['num_epochs']
    warmup_steps = train_cfg.get('warmup_steps', 2500)
    
    # 简单 warmup + cosine 衰减
    def lr_lambda(epoch):
        if epoch < warmup_steps / len(train_loader):
            return epoch / (warmup_steps / len(train_loader))
        progress = (epoch - warmup_steps / len(train_loader)) / \
                   (num_epochs - warmup_steps / len(train_loader))
        return max(0.0, 0.5 * (1 + torch.cos(torch.tensor(torch.pi * progress)).item()))
    
    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)
    
    # 混合精度
    scaler = GradScaler() if train_cfg.get('use_amp', True) and device.type == 'cuda' else None
    
    # TensorBoard
    writer = SummaryWriter(log_dir=str(output_dir / 'tensorboard'))
    
    # 训练循环
    print(f"\n{'='*60}")
    print(f"开始训练 - {num_epochs} epochs")
    print(f"{'='*60}\n")
    
    best_val_loss = float('inf')
    
    for epoch in range(start_epoch, num_epochs):
        epoch_start = time.time()
        
        # 训练
        train_metrics = train_epoch(
            model, train_loader, optimizer, scaler, device,
            epoch, writer, config
        )
        
        # 学习率调整
        scheduler.step()
        current_lr = scheduler.get_last_lr()[0]
        
        # 验证
        val_loss = None
        if val_loader:
            val_loss = validate(model, val_loader, device)
            writer.add_scalar('val/loss', val_loss, epoch)
        
        # 日志
        epoch_time = time.time() - epoch_start
        log_msg = (f"Epoch {epoch+1}/{num_epochs} | "
                   f"Loss: {train_metrics['total_loss']:.4f} | "
                   f"CE: {train_metrics['ce_loss']:.4f} | "
                   f"MAE: {train_metrics['mae_loss']:.4f} | "
                   f"Dialect: {train_metrics['dialect_loss']:.4f} | "
                   f"LR: {current_lr:.2e} | "
                   f"Time: {epoch_time:.1f}s")
        if val_loss:
            log_msg += f" | Val Loss: {val_loss:.4f}"
        print(log_msg)
        
        # 保存 checkpoint
        save_interval = train_cfg.get('save_interval', 1)
        if (epoch + 1) % save_interval == 0:
            ckpt_path = output_dir / f'checkpoint_epoch_{epoch+1}.pt'
            model.save_checkpoint(str(ckpt_path), epoch + 1, optimizer, 
                                  train_metrics['total_loss'])
            print(f"  [SAVED] {ckpt_path}")
        
        # 保存最佳模型
        if val_loss and val_loss < best_val_loss:
            best_val_loss = val_loss
            best_path = output_dir / 'best_model.pt'
            model.save_checkpoint(str(best_path), epoch + 1, optimizer, val_loss)
            print(f"  [BEST] {best_path} (val_loss={val_loss:.4f})")
    
    # 保存最终模型
    final_path = output_dir / 'final_model.pt'
    model.save_checkpoint(str(final_path), num_epochs, optimizer, 
                          train_metrics['total_loss'])
    print(f"\n[SUCCESS] 训练完成！最终模型: {final_path}")
    
    writer.close()


if __name__ == "__main__":
    main()
