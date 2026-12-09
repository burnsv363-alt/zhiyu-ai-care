"""下载并准备 THCHS-30 正则语料（优先测试集/噪声包，避免通用普通话微调退化）。

自动按优先级尝试：
1. OpenSLR 主站 HTTPS (test-noise.tgz, ~1.9GB)
2. hf-mirror.com (FluidInference/THCHS-30-tests 或 changelinglab/thchs30-segment)

输出到 D:/datasets/thchs30/，并统一生成 D:/datasets/thchs30/reg-manifest.jsonl 供 train_lora.py 混入。
"""
from __future__ import annotations

import json
import os
import tarfile
import urllib.request
import wave
from pathlib import Path

OUT_DIR = Path(os.environ.get("THCHS30_DIR", "D:/datasets/thchs30"))
MAX_REG_CLIPS = 300


def _clear_broken_proxies() -> None:
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(k, None)


def _download_modelscope() -> bool:
    trn_check = list(OUT_DIR.rglob("*.trn"))
    if trn_check and any(OUT_DIR.rglob("*.wav")):
        print(f"[thchs30] 已存在标注与音频 ({len(trn_check)} .trn)", flush=True)
        return True
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        from modelscope.hub.snapshot_download import snapshot_download

        print("[thchs30] 正在从魔搭 ModelScope 拉取 OpenDataLab/THCHS-30 (raw/data_thchs30.tgz 含 .trn 标注)...", flush=True)
        local = Path(
            snapshot_download(
                "OpenDataLab/THCHS-30",
                repo_type="dataset",
                allow_patterns=["raw/data_thchs30.tgz"],
                local_dir=str(OUT_DIR),
            )
        )
        tgz = local / "raw" / "data_thchs30.tgz"
        if not tgz.exists():
            cands = list(OUT_DIR.rglob("data_thchs30.tgz"))
            tgz = cands[0] if cands else tgz
        if not tgz.exists():
            print("[thchs30] 未找到下载后的 data_thchs30.tgz", flush=True)
            return False
        print(f"[thchs30] 下载完成 ({tgz.stat().st_size / 1024 / 1024:.0f} MB)，正在抽取标注与 300 条正则音频...", flush=True)
        kept_wavs = 0
        with tarfile.open(tgz, "r:gz") as tf:
            for member in tf:
                if not member.isfile():
                    continue
                if member.name.endswith(".trn"):
                    tf.extract(member, OUT_DIR)
                elif member.name.endswith(".wav") and "/data/" in member.name.replace("\\", "/") and kept_wavs < MAX_REG_CLIPS:
                    tf.extract(member, OUT_DIR)
                    kept_wavs += 1
        return True
    except Exception as e:
        print(f"[thchs30] ModelScope 拉取失败: {e}", flush=True)
        return False


def _download_openslr_tgz() -> bool:
    tgz = OUT_DIR / "test-noise.tgz"
    extracted_dir = OUT_DIR / "test-noise"
    if extracted_dir.exists() and any(extracted_dir.rglob("*.wav")):
        print(f"[thchs30] 已存在解压目录 {extracted_dir}")
        return True
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    urls = [
        "https://www.openslr.org/resources/18/test-noise.tgz",
        "http://www.openslr.org/resources/18/test-noise.tgz",
    ]
    for url in urls:
        try:
            print(f"[thchs30] 尝试下载 {url} → {tgz}")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp, open(tgz, "wb") as f:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total and done % (100 * 1024 * 1024) < 1024 * 1024:
                        print(f"[thchs30] 下载进度: {done / 1024 / 1024:.0f} / {total / 1024 / 1024:.0f} MB")
            print("[thchs30] 下载完成，正在解压...")
            with tarfile.open(tgz, "r:gz") as tf:
                tf.extractall(OUT_DIR)
            return True
        except Exception as e:
            print(f"[thchs30] {url} 失败: {e}")
            if tgz.exists():
                tgz.unlink()
    return False


def _build_manifest_from_wav_dir() -> int:
    wavs = sorted(OUT_DIR.rglob("*.wav"))
    rows: list[dict] = []
    for i, wpath in enumerate(wavs):
        if len(rows) >= MAX_REG_CLIPS:
            break
        # THCHS-30 .trn 标注文件通常在同目录或 data/ 下
        trn = wpath.with_suffix(".wav.trn")
        if not trn.exists():
            trn = wpath.with_suffix(".trn")
        if not trn.exists():
            cands = list(OUT_DIR.rglob(wpath.name + ".trn"))
            trn = cands[0] if cands else trn
        if not trn.exists():
            continue
        lines = [l.strip() for l in trn.read_text(encoding="utf-8", errors="ignore").splitlines() if l.strip()]
        if not lines:
            continue
        ref = lines[0].replace(" ", "")
        if not ref:
            continue
        try:
            with wave.open(str(wpath), "rb") as w:
                ms = int(w.getnframes() * 1000 / w.getframerate())
        except Exception:
            continue
        rows.append({"id": f"th{i+1:04d}", "wav": str(wpath), "audio_ms": ms, "ref": ref, "source": "thchs30"})
    if rows:
        m = OUT_DIR / "reg-manifest.jsonl"
        m.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        print(f"[thchs30] 已生成正则清单 {len(rows)} 条 → {m}")
    return len(rows)


def _download_hf_mirror() -> int:
    os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
    from datasets import load_dataset
    import soundfile as sf

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wav_dir = OUT_DIR / "hf_wavs"
    wav_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for repo in ("FluidInference/THCHS-30-tests", "changelinglab/thchs30-segment"):
        try:
            print(f"[thchs30] 尝试 hf-mirror 数据集 {repo} ...")
            ds = load_dataset(repo, split="train", streaming=True)
            for i, item in enumerate(ds):
                if len(rows) >= MAX_REG_CLIPS:
                    break
                audio = item.get("audio")
                text = (item.get("text") or item.get("sentence") or item.get("transcript") or "").strip().replace(" ", "")
                if not audio or not text:
                    continue
                arr = audio["array"]
                sr = int(audio["sampling_rate"])
                if sr != 16000:
                    continue
                wpath = wav_dir / f"hf_{i:04d}.wav"
                sf.write(str(wpath), arr, 16000, subtype="PCM_16")
                ms = int(len(arr) * 1000 / 16000)
                rows.append({"id": f"hf{i+1:04d}", "wav": str(wpath), "audio_ms": ms, "ref": text, "source": "thchs30-hf"})
            if rows:
                break
        except Exception as e:
            print(f"[thchs30] {repo} 失败: {e}")
    if rows:
        m = OUT_DIR / "reg-manifest.jsonl"
        m.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        print(f"[thchs30] 已通过 hf-mirror 落盘正则清单 {len(rows)} 条 → {m}")
    return len(rows)


def main() -> None:
    _clear_broken_proxies()
    reg = OUT_DIR / "reg-manifest.jsonl"
    if reg.exists() and len(reg.read_text(encoding="utf-8").splitlines()) >= 50:
        print(f"[thchs30] 正则语料已就绪 → {reg}", flush=True)
        return
    if _download_modelscope():
        n = _build_manifest_from_wav_dir()
        if n > 0:
            return
    if _download_hf_mirror() > 0:
        return
    if _download_openslr_tgz():
        n = _build_manifest_from_wav_dir()
        if n > 0:
            return
    raise SystemExit("[thchs30] 所有源均拉取失败，请检查网络连通性")


if __name__ == "__main__":
    main()
