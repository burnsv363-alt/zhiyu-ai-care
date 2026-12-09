"""一键打包纯源码可运行全栈压缩包（dist/zhiyu-v2-source.zip）。
只保留完整可运行的前后端全栈源码、配置、测试与评测脚本（apps/services/packages/scripts/tests/data/eval 与根目录配置）；
严格排除 poster/、docs/、.obsidian/、.vscode/、.husky/、运行库 data/zhiyu.db、.env 密钥、私钥与临时剪辑脚本。"""
from __future__ import annotations

import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dist"
OUT_ZIP = OUT_DIR / "zhiyu-v2-source.zip"
OLD_ZIP = OUT_DIR / "zhiyu-v2-submit.zip"

EXCLUDE_DIRS = {
    ".git", ".next", ".venv", ".venv-voice", ".pytest_cache", ".workbuddy",
    ".qoder-credits", "node_modules", "__pycache__", "models", "dist",
    "snapshots", "certs", "temp", "third_party", "build", ".gradle",
    "poster", "docs", ".obsidian", ".vscode", ".husky", ".agent",
}
EXCLUDE_REL_PREFIXES = (
    "data/keys",
    "data/training",
    "data/asr",
    "apps/mobile-shell/android/build",
    "apps/mobile-shell/android/app/build",
    "apps/mobile-shell/android/.gradle",
)
EXCLUDE_FILES = {
    ".env", ".env.local", ".env.production", ".DS_Store", "Thumbs.db",
    "index.html", "zhiyu.db",
    "record_demo.mjs", "record_demo_v2.mjs", "render_motion_v2.mjs",
    "edit_demo_video.py", "edit_demo_video_v2.py", "mix_piano_bgm.py",
}
EXCLUDE_EXTS = {
    ".pyc", ".pyo", ".log", ".db", ".db-wal", ".db-shm",
    ".pem", ".key", ".crt", ".onnx", ".bin", ".pt", ".safetensors",
}


def should_skip(rel_posix: str, name: str) -> bool:
    if name in EXCLUDE_FILES or name.startswith(".env.") or ".bak" in name or name.endswith(".tsbuildinfo"):
        return True
    if any(rel_posix == p or rel_posix.startswith(p + "/") for p in EXCLUDE_REL_PREFIXES):
        return True
    ext = Path(name).suffix.lower()
    if ext in EXCLUDE_EXTS:
        return True
    return False


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if OLD_ZIP.exists():
        OLD_ZIP.unlink()
        print(f"[pack] 已删除旧版压缩包：{OLD_ZIP}")
    if OUT_ZIP.exists():
        OUT_ZIP.unlink()

    count = 0
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            rel_dir = Path(dirpath).relative_to(ROOT).as_posix()
            if rel_dir != "." and any(rel_dir == p or rel_dir.startswith(p + "/") for p in EXCLUDE_REL_PREFIXES):
                dirnames[:] = []
                continue
            for fn in sorted(filenames):
                full = Path(dirpath) / fn
                rel = full.relative_to(ROOT).as_posix()
                if should_skip(rel, fn):
                    continue
                zf.write(full, arcname=f"zhiyu-v2/{rel}")
                count += 1

        # 附带脱敏后的 .env.example 模板方便复现部署
        env_example = (
            "# 智语 v2 环境变量模板（请复制为 .env 并按实际环境填写）\n"
            "VOICE_ENGINE=sensevoice\n"
            "# Linux 示例：/opt/zhiyu/models/sherpa-ft；不填则默认使用原版 models/sherpa\n"
            "SHERPA_MODEL_DIR=/opt/zhiyu/models/sherpa-ft\n"
            "# 可选：填入 DeepSeek API Key 启用在线整理与方言顺句；留空即纯离线模式\n"
            "LLM_API_KEY=\n"
            "LLM_BASE_URL=https://api.deepseek.com\n"
            "LLM_MODEL=deepseek-chat\n"
            "WEB_ORIGIN=https://YOUR_DOMAIN_OR_IP\n"
        )
        zf.writestr("zhiyu-v2/.env.example", env_example)

    # 安全复核：确认无 .env、私钥、运行库或文档/海报混入
    with zipfile.ZipFile(OUT_ZIP, "r") as zf:
        names = zf.namelist()
        leaked = [n for n in names if n.endswith("/.env") or "/data/keys/" in n or n.endswith(".pem") or n.endswith(".db")]
        assert not leaked, f"安全校验失败，发现敏感或运行库文件：{leaked}"

    size_mb = OUT_ZIP.stat().st_size / (1024 * 1024)
    print(f"[pack] 完成：{OUT_ZIP}")
    print(f"[pack] 共打包 {count + 1} 个纯源码文件，体积 {size_mb:.2f} MB（安全复核通过：0 密钥/私钥/运行库）")


if __name__ == "__main__":
    main()
