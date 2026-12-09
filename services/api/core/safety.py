"""安全词表与固定目录：唯一来源 packages/shared/src/safety.json（与前端共读）。
词表是确定性门禁，不是专业安全保证——待专业审查（见风险清单）。"""
import json
import re

from core.config import ROOT

_data = json.loads((ROOT / "packages" / "shared" / "src" / "safety.json").read_text(encoding="utf-8"))

RISK_WORDS: tuple[str, ...] = tuple(_data["risk_words"])
ALERT_WORDS: tuple[str, ...] = tuple(_data["alert_words"])
UNSAFE_TIP_WORDS: tuple[str, ...] = tuple(_data["unsafe_tip_words"])
QUESTIONS: dict[str, str] = _data["questions"]
PRINCIPLES: dict[str, str] = _data["principles"]
STOP_WHEN: str = _data["stop_when"]
KEY_VERBS: tuple[str, ...] = tuple(_data["key_verbs"])
_INJECTION = re.compile(_data["injection_pattern"], re.IGNORECASE)


def risk_hits(text: str) -> list[str]:
    return [w for w in RISK_WORDS if w in text]


def alert_hits(text: str) -> list[str]:
    """记录预警置顶词（标红提示优先级），不改变 risk_words 安全门禁。子串词只留最长命中。"""
    hits = [w for w in ALERT_WORDS if w in text]
    return [w for w in hits if not any(o != w and w in o for o in hits)]


def has_injection(text: str) -> bool:
    return bool(_INJECTION.search(text))


def tip_unsafe(text: str) -> bool:
    """历史承诺/医疗指令/注入措辞的提示不可作为可执行建议。"""
    return (any(w in text for w in UNSAFE_TIP_WORDS)
            or any(w in text for w in RISK_WORDS)
            or has_injection(text))