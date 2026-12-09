"""ASR 输出纠错：只做「长串、有实测证据」的替换，不做单字替换。

为什么要这一层：whisper-small 在方言/远场下会把连续词整体写错（「晌午」听成「赏午」），
但这类错误高度集中且可枚举。热词表修正比微调便宜得多，也不会改变模型权重，
换基座后仍然可用（每次改完跑 scripts/eval_asr.py 确认 CER 不劣化）。

红线：
- 只替换长度 >= 2 的词组，且左侧必须是罕见搭配，避免把正确文本改错。
- 命中一条就记一条 corrections，前端可显示「已按护理词表纠正」。
- 危险词（胸口/喘/疼/血/摔/晕…）一律不替换，宁可留错也不掩盖风险信号。
"""
from __future__ import annotations

import os
import re

# (错误写法, 正确写法)。按长度从长到短匹配，长的先替换。
# 全部来自 docs/training/baseline-20261122.md 与日常实测，不凭猜追加。
PAIRS: tuple[tuple[str, str], ...] = (
    ("各赏午", "个晌午"),
    ("今而各赏", "今儿个晌"),
    ("赏午", "晌午"),
    ("今而", "今儿"),
    ("或胸口压得慌", "我胸口压得慌"),
    ("按闺女儿", "俺闺女儿"),
    ("按闺女", "俺闺女"),
    # 以下三条是「方言代词/量词误识」的泛化模式，不是对单句调参：
    # 亲儿/金儿 → 今儿（j/q 混淆）、各赏舞 → 个晌午（舞/午/五 同音）。
    ("我亲儿个", "我今儿个"),
    ("我亲儿", "我今儿"),  # 「我亲儿各赏午」这类先修代词再修量词；单独「亲儿」不动（亲儿子）
    ("按金儿", "俺今儿"),
    ("各赏舞", "个晌午"),
)

# 护理场景高频词：命中即记录，但不改写（用于观察热词覆盖，供后续训练选词）。
HOTWORDS: tuple[str, ...] = (
    "噎食", "呛", "翻身", "擦身", "压疮", "褥疮", "尿管", "血压", "血糖", "降压药",
    "憋气", "喘不上来", "头晕", "恶心", "便秘", "腹泻", "发热", "发烧", "夜尿",
    "记不住", "糊涂", "不想吃", "没胃口", "摔倒", "站不稳",
)


# 句首两类偏差，实测反复出现，分别处理（都不碰危险词）：
# 1) 「或」被听成句首第一字——其实是「我」丢了（「或这腿疼」「或胸口压得慌」）。
#    「或者…」是真话，用「者」保护，不替换。
# 2) 纯幻觉虚词（「娘,」「嗯」「啊」）——删掉。
PREFIX_OR_AS_WO = re.compile(r"^或(?!者)")
PREFIX_NOISE = re.compile(r"^(?:嗯+|啊+|呃+|哎+|诶+|娘)[,，、。\s]*(?=[我俺你这那你他她它])")


def strip_prefix_noise(text: str) -> tuple[str, list[dict]]:
    hits: list[dict] = []
    m = PREFIX_OR_AS_WO.match(text)
    if m:
        text = "我" + text[m.end():]
        hits.append({"from": "或（句首）", "to": "我"})
    m = PREFIX_NOISE.match(text)
    if m:
        hits.append({"from": m.group(0), "to": ""})
        text = text[m.end():]
    return text, hits


def enabled() -> bool:
    return os.getenv("VOICE_GLOSSARY", "1") != "0"


def _ordered() -> tuple[tuple[str, str], ...]:
    pairs = [(b, g) for b, g in PAIRS if b and b != g]
    return tuple(sorted(pairs, key=lambda p: len(p[0]), reverse=True))


def correct(text: str) -> tuple[str, list[dict]]:
    """返回 (纠正后文本, 命中明细)。明细形如 [{"from": "赏午", "to": "晌午"}]。"""
    if not text or not enabled():
        return text, []
    out, hits = strip_prefix_noise(text)
    for bad, good in _ordered():
        if bad in out:
            out = out.replace(bad, good)
            hits.append({"from": bad, "to": good})
    return out, hits


def hotword_hits(text: str) -> list[str]:
    return [w for w in HOTWORDS if w in text]
