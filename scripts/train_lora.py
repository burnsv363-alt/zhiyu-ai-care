"""Whisper-small LoRA 微调 + 合并 + CTranslate2 int8 导出脚本（适配 RTX 4060 8G 显存）。

用法：
  # 1 步冒烟测试（验证 CUDA、显存、LoRA 与 int8 导出链路）
  node scripts/py.mjs scripts/train_lora.py --smoke-test

  # 正式训练（读取 inbox-manifest.jsonl + manifest.jsonl + THCHS-30 正则混合）
  node scripts/py.mjs scripts/train_lora.py --epochs 5
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _load_wav_16k(path: str) -> list[float]:
    import numpy as np
    with wave.open(path, "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1, f"非 16k 单声道 WAV: {path}"
        pcm = w.readframes(w.getnframes())
    return (np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0).tolist()


def _load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


@dataclass
class DataCollatorSpeechSeq2Seq:
    processor: Any

    def __call__(self, features: list[dict]) -> dict:
        import torch
        input_features = [{"input_features": f["input_features"]} for f in features]
        batch = self.processor.feature_extractor.pad(input_features, return_tensors="pt")
        label_features = [{"input_ids": f["labels"]} for f in features]
        labels_batch = self.processor.tokenizer.pad(label_features, return_tensors="pt")
        labels = labels_batch["input_ids"].masked_fill(labels_batch.attention_mask.ne(1), -100)
        if (labels[:, 0] == self.processor.tokenizer.bos_token_id).all().cpu().item():
            labels = labels[:, 1:]
        batch["labels"] = labels
        return batch


def main() -> None:
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(k, None)

    ap = argparse.ArgumentParser()
    ap.add_argument("--base-model", default="openai/whisper-small")
    ap.add_argument("--epochs", type=int, default=5)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--lora-r", type=int, default=16)
    ap.add_argument("--reg-ratio", type=float, default=0.5, help="正则普通话样本占主训练样本的比例")
    ap.add_argument("--reg-count", type=int, default=-1, help="显式指定混入正则样本条数（>=0 时覆盖比例）")
    ap.add_argument("--smoke-test", action="store_true", help="只跑 2 步验证显存与导出链路")
    ap.add_argument("--out-dir", default=str(ROOT / "models" / "whisper-small-lora-int8"))
    args = ap.parse_args()

    import torch
    import ctranslate2
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model
    from transformers import (
        Seq2SeqTrainer,
        Seq2SeqTrainingArguments,
        WhisperForConditionalGeneration,
        WhisperProcessor,
    )

    if not torch.cuda.is_available():
        raise SystemExit("未检测到 CUDA GPU，请确认已安装 CUDA 版 PyTorch")
    print(f"[lora] 使用设备: {torch.cuda.get_device_name(0)}")

    inbox_rows = _load_jsonl(ROOT / "data" / "training" / "inbox-manifest.jsonl")
    real_rows = _load_jsonl(ROOT / "data" / "training" / "henan-real-train.jsonl")
    synth_rows = _load_jsonl(ROOT / "data" / "training" / "gemini-henan-synth.jsonl")
    seed_rows = [r for r in _load_jsonl(ROOT / "data" / "training" / "manifest.jsonl") if not r.get("withdrawn")]
    train_rows = inbox_rows + real_rows + synth_rows + seed_rows
    if not train_rows:
        raise SystemExit("没有找到任何训练样本")

    reg_path = Path(os.environ.get("THCHS30_DIR", "D:/datasets/thchs30")) / "reg-manifest.jsonl"
    reg_rows = _load_jsonl(reg_path)
    if args.reg_count >= 0:
        reg_limit = min(len(reg_rows), args.reg_count)
    else:
        reg_limit = min(len(reg_rows), max(5 if args.smoke_test else 0, int(len(train_rows) * args.reg_ratio)))
    combined = train_rows + reg_rows[:reg_limit]
    print(f"[lora] 样本构成: 主集 {len(train_rows)} 条 + THCHS-30 正则 {reg_limit} 条 = {len(combined)} 条")

    if args.smoke_test:
        combined = combined[:8]

    processor = WhisperProcessor.from_pretrained(args.base_model, language="Chinese", task="transcribe")
    model = WhisperForConditionalGeneration.from_pretrained(args.base_model)
    model.config.forced_decoder_ids = None
    model.config.suppress_tokens = []
    model.enable_input_require_grads()
    model.gradient_checkpointing_enable()

    lora_cfg = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_r * 2,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
        lora_dropout=0.05,
        bias="none",
    )
    model = get_peft_model(model, lora_cfg)
    model.print_trainable_parameters()

    records = []
    for r in combined:
        try:
            arr = _load_wav_16k(r["wav"])
        except Exception as e:
            print(f"[lora] 跳过损坏音频 {r['wav']}: {e}")
            continue
        feats = processor.feature_extractor(arr, sampling_rate=16000).input_features[0]
        labels = processor.tokenizer(r["ref"]).input_ids
        records.append({"input_features": feats, "labels": labels})

    ds = Dataset.from_list(records)
    work_dir = ROOT / "temp" / "lora-work"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    train_args = Seq2SeqTrainingArguments(
        output_dir=str(work_dir / "ckpt"),
        per_device_train_batch_size=4,
        gradient_accumulation_steps=4,
        learning_rate=args.lr,
        warmup_steps=2 if args.smoke_test else 20,
        max_steps=2 if args.smoke_test else -1,
        num_train_epochs=args.epochs,
        fp16=True,
        logging_steps=1 if args.smoke_test else 10,
        save_strategy="no",
        remove_unused_columns=False,
        report_to=[],
    )

    trainer = Seq2SeqTrainer(
        args=train_args,
        model=model,
        train_dataset=ds,
        data_collator=DataCollatorSpeechSeq2Seq(processor=processor),
    )
    trainer.train()

    merged_dir = work_dir / "merged"
    merged_model = model.merge_and_unload()
    merged_model.save_pretrained(str(merged_dir))
    processor.save_pretrained(str(merged_dir))

    out_dir = Path(args.out_dir)
    if args.smoke_test:
        out_dir = ROOT / "temp" / "whisper-small-lora-smoke-int8"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    print(f"[lora] 正在转换 CTranslate2 int8 → {out_dir}")
    conv = ctranslate2.converters.TransformersConverter(str(merged_dir))
    conv.convert(str(out_dir), quantization="int8", force=True)
    for fname in ("tokenizer.json", "tokenizer_config.json", "preprocessor_config.json", "processor_config.json"):
        src_f = merged_dir / fname
        if src_f.exists():
            shutil.copy2(src_f, out_dir / fname)
    if not (out_dir / "preprocessor_config.json").exists() and (merged_dir / "processor_config.json").exists():
        shutil.copy2(merged_dir / "processor_config.json", out_dir / "preprocessor_config.json")
    print(f"[lora] 全部完成！产物目录: {out_dir}")


if __name__ == "__main__":
    main()
