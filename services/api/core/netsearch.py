"""联网检索：主源 ddgs（DuckDuckGo 官方反爬处理过的库，无需 key），bocha/bing 有 key 时可用。
白名单分两档：authority（政府/学会/权威医学机构）/ credible（有署名的科普站），检索结果按档位标注。
非白名单一律丢弃；联网回答强制免责声明（qa 服务端追加，不信任模型自觉）。
所有对外错误文案一律脱敏：不把异常类名/堆栈/URL 抛给护理员。
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

# 一档：政府/学会/权威医学机构（可直接作为依据）
AUTHORITY = (
    "nhc.gov.cn", "gov.cn", "who.int", "chinacdc.cn", "cma.org.cn", "nursing.org.cn",
    "dxy.cn", "yiigle.com", "msdmanuals.cn", "medlive.cn",
    "mayoclinic.org", "clevelandclinic.org", "nhs.uk", "cdc.gov",
)
# 二档：有署名/有编辑审核的公开科普（只能作参考，回答里必须标"科普来源"）
CREDIBLE = (
    "health.baidu.com", "familydoctor.cn", "haodf.com", "guahao.com",
    "medsci.cn", "cn-healthcare.com", "39.net", "yixue.com",
)
# 兼容旧调用（qa 的 /qa/meta 用它把白名单吐给前端）
WHITELIST = AUTHORITY + CREDIBLE

DISCLAIMER = "以上信息来源于网络公开医疗资讯，仅供参考，请结合医嘱执行"
NET_MARK = "非机构建议"

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
_TIMEOUT = float(os.getenv("NET_TIMEOUT", "12"))

# 对外可见的失败原因只有这一句；真正原因只写日志，不进 UI、不进问答回答。
UNAVAILABLE = "联网检索暂时不可用"


class NetUnavailable(Exception):
    """搜索源不可用/未配置/被墙：上层走降级（模型兜底或拒答+转专业），不硬猜。"""


def tier_of(url: str) -> str | None:
    """返回 authority / credible / None。"""
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except ValueError:
        return None
    if not host:
        return None
    extra = [d.strip().lower() for d in os.getenv("NET_WHITELIST_EXTRA", "").split(",") if d.strip()]
    def _hit(pool) -> bool:
        return any(host == d or host.endswith("." + d) for d in tuple(pool) + tuple(extra))
    if _hit(AUTHORITY):
        return "authority"
    if _hit(CREDIBLE):
        return "credible"
    return None


def host_allowed(url: str) -> bool:
    return tier_of(url) is not None


def _simplify(query: str) -> str:
    """检索式归一：合并空白、去掉标点堆、限制长度（ddgs 对长中文短语常返回空）。"""
    q = " ".join((query or "").split())
    for ch in ("？", "。", "，", "、", "；", "！"):
        q = q.replace(ch, " ")
    q = " ".join(q.split())
    return q[:40]


def _ddgs(query: str, max_results: int) -> list[dict]:
    try:
        from ddgs import DDGS
    except ImportError:
        raise NetUnavailable(UNAVAILABLE) from None
    try:
        rows = DDGS().text(query, max_results=max_results, region="cn-zh")
    except Exception:  # noqa: BLE001 限流/无结果/被墙都归为不可用，原因不外传
        raise NetUnavailable(UNAVAILABLE) from None
    return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")}
            for r in rows if r.get("href")]


def _bocha(query: str, max_results: int) -> list[dict]:
    key = os.getenv("BOCHA_API_KEY", "")
    if not key:
        raise NetUnavailable(UNAVAILABLE)
    req = urllib.request.Request(
        "https://api.bochaai.com/v1/web-search",
        data=json.dumps({"query": query, "summary": True, "count": max_results}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
            data = json.loads(r.read(1 << 20))
    except Exception:  # noqa: BLE001
        raise NetUnavailable(UNAVAILABLE) from None
    pages = ((data.get("data") or {}).get("webPages") or {}).get("value") or []
    return [{"title": p.get("name", ""), "url": p.get("url", ""), "snippet": p.get("snippet", "")}
            for p in pages]


def _bing(query: str, max_results: int) -> list[dict]:
    key = os.getenv("BING_API_KEY", "")
    if not key:
        raise NetUnavailable(UNAVAILABLE)
    url = "https://api.bing.microsoft.com/v7.0/search?q=" + urllib.parse.quote(query) + f"&count={max_results}"
    req = urllib.request.Request(url, headers={"Ocp-Apim-Subscription-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
            data = json.loads(r.read(1 << 20))
    except Exception:  # noqa: BLE001
        raise NetUnavailable(UNAVAILABLE) from None
    pages = (data.get("webPages") or {}).get("value") or []
    return [{"title": p.get("name", ""), "url": p.get("url", ""), "snippet": p.get("snippet", "")}
            for p in pages]


_PROVIDERS = {"ddgs": _ddgs, "duckduckgo": _ddgs, "bocha": _bocha, "bing": _bing}
_FALLBACK = ("ddgs", "bocha", "bing")


def net_enabled() -> bool:
    return os.getenv("NET_ENABLED", "1") == "1"


def search_raw(query: str, max_results: int = 8) -> list[dict]:
    """按 NET_PROVIDER 优先、其余兜底的顺序尝试；原式无结果时用化简式再试一次。"""
    if not net_enabled():
        raise NetUnavailable("联网检索已在配置里关闭")
    first = os.getenv("NET_PROVIDER", "ddgs").lower()
    order = [first] + [p for p in _FALLBACK if p != first]
    queries = [q for q in dict.fromkeys([_simplify(query), _simplify(query).replace(" ", "")]) if q]
    for q in queries:
        for name in order:
            fn = _PROVIDERS.get(name)
            if fn is None:
                continue
            try:
                rows = fn(q, max_results)
            except NetUnavailable:
                continue
            except Exception:  # noqa: BLE001
                continue
            if rows:
                return rows
    raise NetUnavailable(UNAVAILABLE)


def search_filtered(query: str, max_results: int = 8) -> list[dict]:
    """白名单过滤：非白名单 URL 一律丢弃；权威档排在前，结果带 tier 供上层标注。"""
    rows = search_raw(query, max_results)
    kept = []
    for r in rows:
        url = r.get("url") or ""
        tier = tier_of(url)
        if tier:
            kept.append({**r, "tier": tier})
    if not kept:
        raise NetUnavailable("检索到结果但都不在权威白名单内")
    kept.sort(key=lambda r: 0 if r["tier"] == "authority" else 1)
    return kept[:3]
