"""SenseVoiceSmall 河南方言 + 养老护理微调与 sherpa-onnx int8 导出脚本（RTX 4060 8G）。

安全设计：
- 绝不覆盖原版 models/sherpa/sensevoice/model.int8.onnx，产物独立输出到 models/sherpa/sensevoice-ft/。
- 冻结底层声学编码器（embed + encoders0 + encoders[:42]），仅微调高层语义/方言层（encoders[42:] + tp_encoders + ctc），
  并混入 THCHS-30 普通话正则样本，防止普通话退化。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _load_wav_16k(path: str):
    import numpy as np
    with wave.open(path, "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1, f"非 16k 单声道 WAV: {path}"
        pcm = w.readframes(w.getnframes())
    # FunASR WavFrontend 期望 float32 范围 [-1, 1]（内部按 torchaudio/kaldi 缩放到 int16）
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def main() -> None:
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(k, None)

    ap = argparse.ArgumentParser()
    ap.add_argument("--base-dir", default=r"D:\datasets\sensevoice-base")
    ap.add_argument("--orig-onnx", default=str(ROOT / "models" / "sherpa" / "sensevoice" / "model.int8.onnx"))
    ap.add_argument("--out-dir", default=str(ROOT / "models" / "sherpa" / "sensevoice-ft"))
    ap.add_argument("--ckpt", default=str(ROOT / "temp" / "sensevoice-ft.pt"))
    ap.add_argument("--train-only", action="store_true", help="仅训练并保存 --ckpt，之后用 --export-only 在干净进程导出")
    ap.add_argument("--export-only", action="store_true", help="跳过训练，直接把 --ckpt 导出为 sherpa-onnx int8")
    ap.add_argument("--epochs", type=int, default=5)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--batch-size", type=int, default=2)
    ap.add_argument("--grad-accum", type=int, default=4)
    ap.add_argument("--reg-count", type=int, default=120)
    ap.add_argument("--unfreeze-tp", type=int, default=10, help="解冻 tp_encoders 顶部几层（共20层）")
    args = ap.parse_args()

    import gc
    import numpy as np
    import onnx
    import onnxruntime as ort
    from onnxruntime.quantization import QuantType, quantize_dynamic
    import sentencepiece as spm
    import torch
    from funasr import AutoModel

    def _export_onnx(model_cpu, out_dir: Path, orig_onnx: str) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        # onnx C++ shape_inference 在 Windows 下不认含中文路径（如 D:\黑客松），先在纯 ASCII 目录导出量化再移入
        ascii_tmp = Path(r"D:\datasets\sv_export_tmp")
        if ascii_tmp.exists():
            shutil.rmtree(ascii_tmp)
        ascii_tmp.mkdir(parents=True, exist_ok=True)
        fp32_onnx = ascii_tmp / "model.fp32.onnx"
        int8_tmp = ascii_tmp / "model.int8.onnx"
        int8_onnx = out_dir / "model.int8.onnx"

        class SherpaExportWrapper(torch.nn.Module):
            def __init__(self, m):
                super().__init__()
                self.m = m

            def forward(self, x, x_length, language, text_norm):
                language_query = self.m.embed(language.to(torch.long)).unsqueeze(1)
                text_norm_query = self.m.embed(text_norm.to(torch.long)).unsqueeze(1)
                event_emo_query = self.m.embed(
                    torch.tensor([[1, 2]], dtype=torch.long, device=x.device)
                ).expand(x.size(0), -1, -1)
                speech = torch.cat([language_query, event_emo_query, text_norm_query, x], dim=1)
                enc_out, _ = self.m.encoder(speech, x_length + 4)
                return self.m.ctc.ctc_lo(enc_out)

        model_cpu.eval()
        wrapper = SherpaExportWrapper(model_cpu).eval()
        dummy_x = torch.randn(1, 30, 560, dtype=torch.float32)
        dummy_len = torch.tensor([30], dtype=torch.int32)
        dummy_lang = torch.tensor([3], dtype=torch.int32)
        dummy_norm = torch.tensor([14], dtype=torch.int32)

        print(f"[sv-ft] 正在导出 ONNX → {fp32_onnx}", flush=True)
        with torch.no_grad():
            torch.onnx.export(
                wrapper,
                (dummy_x, dummy_len, dummy_lang, dummy_norm),
                str(fp32_onnx),
                opset_version=14,
                do_constant_folding=True,
                input_names=["x", "x_length", "language", "text_norm"],
                output_names=["logits"],
                dynamic_axes={
                    "x": {0: "N", 1: "T"},
                    "x_length": {0: "N"},
                    "language": {0: "N"},
                    "text_norm": {0: "N"},
                    "logits": {0: "N", 1: "T"},
                },
                dynamo=False,
            )
        del wrapper, model_cpu
        gc.collect()

        orig_meta = ort.InferenceSession(orig_onnx, providers=["CPUExecutionProvider"]).get_modelmeta().custom_metadata_map
        om = onnx.load(str(fp32_onnx))
        for k, v in orig_meta.items():
            p = om.metadata_props.add()
            p.key = k
            p.value = v
        onnx.save(om, str(fp32_onnx))
        del om
        gc.collect()

        print(f"[sv-ft] 正在动态 int8 量化 → {int8_tmp}", flush=True)
        quantize_dynamic(
            model_input=str(fp32_onnx),
            model_output=str(int8_tmp),
            op_types_to_quantize=["MatMul"],
            weight_type=QuantType.QUInt8,
        )
        shutil.move(str(int8_tmp), str(int8_onnx))
        shutil.rmtree(ascii_tmp, ignore_errors=True)

        orig_tokens = Path(orig_onnx).parent / "tokens.txt"
        if orig_tokens.exists():
            shutil.copy2(orig_tokens, out_dir / "tokens.txt")
        print(f"[sv-ft] 全部完成！微调产物: {int8_onnx} ({int8_onnx.stat().st_size / 1e6:.1f} MB)", flush=True)

    if args.export_only:
        am = AutoModel(model=args.base_dir, device="cpu", disable_update=True)
        model_cpu = am.model.cpu()
        ckpt_path = Path(args.ckpt)
        if ckpt_path.exists():
            sd = torch.load(str(ckpt_path), map_location="cpu", weights_only=True)
            model_cpu.load_state_dict(sd, strict=True)
            print(f"[sv-ft] 已加载微调权重: {ckpt_path}", flush=True)
        _export_onnx(model_cpu, Path(args.out_dir), args.orig_onnx)
        return

    if not torch.cuda.is_available():
        raise SystemExit("未检测到 CUDA GPU")
    device = torch.device("cuda")
    print(f"[sv-ft] 使用设备: {torch.cuda.get_device_name(0)}", flush=True)

    # 1. 组装训练集（测试集 henan-real-test.jsonl 与 THCHS-30[200:220] 完全隔离）
    inbox_rows = _load_jsonl(ROOT / "data" / "training" / "inbox-manifest.jsonl")
    real_rows = _load_jsonl(ROOT / "data" / "training" / "henan-real-train.jsonl")
    synth_rows = _load_jsonl(ROOT / "data" / "training" / "gemini-henan-synth.jsonl")
    seed_rows = [r for r in _load_jsonl(ROOT / "data" / "training" / "manifest.jsonl") if not r.get("withdrawn")]
    reg_path = Path(os.environ.get("THCHS30_DIR", "D:/datasets/thchs30")) / "reg-manifest.jsonl"
    reg_rows = _load_jsonl(reg_path)[: args.reg_count]

    # 适当给真实河南话样本 2x 采样权重，平衡 THCHS-30 普通话正则
    train_rows = inbox_rows + real_rows + real_rows + synth_rows + seed_rows + reg_rows
    print(
        f"[sv-ft] 样本构成: 真人河南 {len(real_rows)}x2 + TTS {len(synth_rows)} + 基准 {len(seed_rows)} "
        f"+ THCHS-30 正则 {len(reg_rows)} = {len(train_rows)} 条",
        flush=True,
    )

    # 2. 加载基座模型与前端/分词器
    am = AutoModel(model=args.base_dir, device="cuda", disable_update=True)
    model = am.model.to(device)
    frontend = am.kwargs["frontend"]
    sp = spm.SentencePieceProcessor()
    sp.load(str(Path(args.base_dir) / "chn_jpn_yue_eng_ko_spectok.bpe.model"))

    # 特殊前缀 token: <|zh|>, <|NEUTRAL|>, <|Speech|>, <|withitn|>
    PREFIX_IDS = [24884, 25004, 24993, 25016]

    # 3. 预提取所有 LFR+CMVN 声学特征（约几秒，训练期不再重复算前端）
    samples: list[tuple[torch.Tensor, list[int]]] = []
    skipped = 0
    for r in train_rows:
        ref = (r.get("ref") or "").strip()
        if not ref:
            continue
        toks = sp.encode(ref, out_type=int)
        if not toks or len(toks) > 160:
            skipped += 1
            continue
        try:
            wav = _load_wav_16k(r["wav"])
            wav_t = torch.from_numpy(wav).unsqueeze(0)
            wav_len = torch.tensor([len(wav)], dtype=torch.int32)
            feats, feats_len = frontend(wav_t, wav_len)
            f = feats[0, : int(feats_len[0])].detach().cpu().float()
        except Exception as e:
            print(f"[sv-ft] 跳过样本 {r.get('id')}: {e}", flush=True)
            skipped += 1
            continue
        # CTC 要求帧数严格大于目标 token 数
        if f.shape[0] <= len(toks) + 4 or f.shape[0] > 500:
            skipped += 1
            continue
        samples.append((f, PREFIX_IDS + toks))

    if not samples:
        raise SystemExit("没有可用训练样本")
    print(
        f"[sv-ft] 有效特征 {len(samples)} 条（跳过 {skipped}），首条特征 shape={tuple(samples[0][0].shape)} "
        f"mean={samples[0][0].mean():.3f} std={samples[0][0].std():.3f}",
        flush=True,
    )

    # 4. 冻结底层声学编码器，仅解冻顶部 TP 语义层 + CTC（显存低且保普通话）
    for p in model.parameters():
        p.requires_grad = False
    n_tp = len(model.encoder.tp_encoders)
    start_tp = max(0, n_tp - args.unfreeze_tp)
    for i in range(start_tp, n_tp):
        for p in model.encoder.tp_encoders[i].parameters():
            p.requires_grad = True
    for mod in (model.encoder.tp_norm, model.ctc):
        for p in mod.parameters():
            p.requires_grad = True

    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    print(f"[sv-ft] 可训练参数: {trainable:,} / {total:,} ({100.0 * trainable / total:.1f}%)", flush=True)

    # 5. 训练循环（batch_size=1 + grad_accum=8，bfloat16 前向 + float32 CTC loss，防 OOM）
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.01)
    micro_per_epoch = math.ceil(len(samples) / args.batch_size)
    steps_per_epoch = math.ceil(micro_per_epoch / args.grad_accum)
    total_steps = steps_per_epoch * args.epochs
    warmup_steps = max(5, int(total_steps * 0.1))

    def lr_lambda(step: int) -> float:
        if step < warmup_steps:
            return float(step + 1) / float(warmup_steps)
        prog = (step - warmup_steps) / max(1, total_steps - warmup_steps)
        return max(0.05, 0.5 * (1.0 + math.cos(math.pi * prog)))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)
    rng = random.Random(42)

    model.train()
    t0 = time.perf_counter()
    global_step = 0
    for ep in range(1, args.epochs + 1):
        rng.shuffle(samples)
        ep_loss = 0.0
        n_micro = 0
        optimizer.zero_grad(set_to_none=True)
        for step_idx, i in enumerate(range(0, len(samples), args.batch_size), 1):
            batch = samples[i : i + args.batch_size]
            max_f = max(x[0].shape[0] for x in batch)
            max_t = max(len(x[1]) for x in batch)
            bs = len(batch)
            speech = torch.zeros((bs, max_f, batch[0][0].shape[1]), dtype=torch.float32)
            speech_lens = torch.zeros((bs,), dtype=torch.int32)
            text = torch.full((bs, max_t), -1, dtype=torch.long)
            text_lens = torch.zeros((bs,), dtype=torch.int32)
            for b, (feat, ids) in enumerate(batch):
                speech[b, : feat.shape[0]] = feat
                speech_lens[b] = feat.shape[0]
                text[b, : len(ids)] = torch.tensor(ids, dtype=torch.long)
                text_lens[b] = len(ids)

            speech = speech.to(device)
            speech_lens = speech_lens.to(device)
            text = text.to(device)
            text_lens = text_lens.to(device)

            with torch.amp.autocast("cuda", dtype=torch.bfloat16):
                enc_out, enc_lens = model.encode(speech, speech_lens, text)
            enc_out_fp32 = enc_out.float()
            loss_ctc, _ = model._calc_ctc_loss(
                enc_out_fp32[:, 4:, :], enc_lens - 4, text[:, 4:], text_lens - 4
            )
            loss_rich, _ = model._calc_rich_ce_loss(enc_out_fp32[:, :4, :], text[:, :4])
            loss = loss_ctc + 0.1 * loss_rich
            if not torch.isfinite(loss):
                continue
            (loss / args.grad_accum).backward()
            ep_loss += float(loss.item())
            n_micro += 1
            if step_idx % args.grad_accum == 0 or i + args.batch_size >= len(samples):
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)
                global_step += 1

        print(
            f"[sv-ft] epoch {ep}/{args.epochs} loss={ep_loss / max(1, n_micro):.4f} "
            f"lr={scheduler.get_last_lr()[0]:.2e} elapsed={time.perf_counter() - t0:.1f}s",
            flush=True,
        )

    # 6. 先保存权重到磁盘（绝不丢训练成果），再释放训练内存并导出 ONNX
    ckpt_path = Path(args.ckpt)
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), str(ckpt_path))
    print(f"[sv-ft] 已保存微调权重 → {ckpt_path}", flush=True)
    if args.train_only:
        return

    del optimizer, scheduler, samples, params
    model.eval().cpu()
    torch.cuda.empty_cache()
    gc.collect()
    _export_onnx(model, Path(args.out_dir), args.orig_onnx)


if __name__ == "__main__":
    main()
