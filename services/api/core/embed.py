"""S11 本地 embedding：bge-small-zh-v1.5 int8 ONNX（CLS pooling + L2 归一化）。
权重 models/embed/bge-small-zh-int8/（gitignore，hf-mirror 下载）；缺失=available() False，
调用方降级（意图检索退 bigram、KB 上传拒收），不静默硬猜。向量只在本机算，不出院。"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
MODEL_DIR = Path(os.getenv("EMBED_MODEL_DIR", str(ROOT / "models" / "embed" / "bge-small-zh-int8")))


class Embedder:
    def __init__(self) -> None:
        self._sess = None
        self._tok = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        return (MODEL_DIR / "model_int8.onnx").exists() and (MODEL_DIR / "tokenizer.json").exists()

    def _load(self):
        with self._lock:
            if self._sess is None:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                self._sess = ort.InferenceSession(
                    str(MODEL_DIR / "model_int8.onnx"), providers=["CPUExecutionProvider"])
                self._tok = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
                pad = self._tok.token_to_id("[PAD]")
                self._tok.enable_padding(pad_id=pad if pad is not None else 0, pad_token="[PAD]")
                self._tok.enable_truncation(max_length=512)
        return self._sess, self._tok

    def encode(self, texts: list[str]) -> np.ndarray:
        sess, tok = self._load()
        enc = tok.encode_batch(texts)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in {i.name for i in sess.get_inputs()}:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = sess.run(None, feed)[0]
        cls = hidden[:, 0]
        norm = np.linalg.norm(cls, axis=1, keepdims=True)
        return (cls / np.maximum(norm, 1e-9)).astype(np.float32)


_EMBEDDER = Embedder()


def get_embedder() -> Embedder:
    return _EMBEDDER


def cos(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b))  # 已 L2 归一化


def to_blob(v: np.ndarray) -> bytes:
    return v.astype("<f4").tobytes()


def from_blob(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype="<f4")
