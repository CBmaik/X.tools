"""Agent 联网工具：fetch_url / web_search。"""

from __future__ import annotations

import html as html_lib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any

FETCH_DEFAULT_MAX_CHARS = 8_000
FETCH_MAX_CHARS_CAP = 24_000
FETCH_TIMEOUT_SEC = 25
FETCH_MAX_BYTES = 2_000_000
FETCH_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
WEB_SEARCH_MAX_RESULTS_CAP = 8
WEB_SEARCH_DEFAULT_RESULTS = 5


class _HTMLTextExtractor(HTMLParser):
    """粗提取可见文本与 title。"""

    _SKIP = frozenset({"script", "style", "noscript", "svg", "template"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        t = tag.lower()
        if t in self._SKIP:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if t == "title":
            self._in_title = True
        if t in {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "section"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP and self._skip_depth:
            self._skip_depth -= 1
            return
        if t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = str(data or "")
        if self._in_title:
            self.title += text
            return
        if text.strip():
            self._parts.append(text)

    def text(self) -> str:
        raw = "".join(self._parts)
        raw = re.sub(r"[ \t\f\v]+", " ", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def _http_get(
    url: str,
    *,
    timeout_sec: float,
    max_bytes: int = FETCH_MAX_BYTES,
    headers: dict[str, str] | None = None,
) -> tuple[bytes, str]:
    req_headers = {
        "User-Agent": FETCH_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
        final = str(resp.geturl() or url)
        chunks: list[bytes] = []
        total = 0
        while True:
            block = resp.read(64 * 1024)
            if not block:
                break
            chunks.append(block)
            total += len(block)
            if total >= max_bytes:
                break
        return b"".join(chunks), final


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    *,
    timeout_sec: float,
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": FETCH_USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
        raw = resp.read(FETCH_MAX_BYTES)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError("响应不是 JSON 对象")
    return data


def _decode_body(raw: bytes) -> str:
    try:
        return raw.decode("utf-8", errors="replace")
    except LookupError:
        return raw.decode("latin-1", errors="replace")


def _html_to_text(html: str) -> tuple[str, str]:
    parser = _HTMLTextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        plain = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", html)
        plain = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", plain)
        plain = re.sub(r"(?s)<[^>]+>", " ", plain)
        plain = html_lib.unescape(plain)
        plain = re.sub(r"\s+", " ", plain).strip()
        return "", plain
    return parser.title.strip(), parser.text()


def _clamp_max_chars(raw: Any) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = FETCH_DEFAULT_MAX_CHARS
    return max(500, min(n, FETCH_MAX_CHARS_CAP))


def fetch_url(
    url: str,
    *,
    max_chars: int = FETCH_DEFAULT_MAX_CHARS,
    timeout_sec: float = FETCH_TIMEOUT_SEC,
) -> dict[str, Any]:
    """抓取网页并返回可见文本。"""
    target = str(url or "").strip()
    if not target:
        return {"ok": False, "tool": "fetch_url", "error": "缺少 url", "url": ""}
    parsed = urllib.parse.urlparse(target)
    if parsed.scheme.lower() not in {"http", "https"}:
        return {
            "ok": False,
            "tool": "fetch_url",
            "error": "仅支持 http/https URL",
            "url": target,
        }
    if not parsed.netloc:
        return {
            "ok": False,
            "tool": "fetch_url",
            "error": "URL 无效",
            "url": target,
        }
    limit = _clamp_max_chars(max_chars)
    try:
        raw, final_url = _http_get(target, timeout_sec=timeout_sec)
    except urllib.error.HTTPError as exc:
        return {
            "ok": False,
            "tool": "fetch_url",
            "error": f"HTTP {exc.code}: {exc.reason}",
            "url": target,
        }
    except urllib.error.URLError as exc:
        return {
            "ok": False,
            "tool": "fetch_url",
            "error": f"网络错误：{exc.reason}",
            "url": target,
        }
    except TimeoutError:
        return {
            "ok": False,
            "tool": "fetch_url",
            "error": f"请求超时（>{int(timeout_sec)}s）",
            "url": target,
        }
    except OSError as exc:
        return {
            "ok": False,
            "tool": "fetch_url",
            "error": f"无法访问：{exc}",
            "url": target,
        }

    text_body = _decode_body(raw)
    title = ""
    if re.search(r"<html|<body|<div|<p\b", text_body[:2000], re.I):
        title, text_body = _html_to_text(text_body)
    truncated = len(text_body) > limit
    if truncated:
        text_body = text_body[:limit].rstrip() + "\n…（已截断）"
    host = urllib.parse.urlparse(final_url).netloc
    return {
        "ok": True,
        "tool": "fetch_url",
        "url": final_url or target,
        "title": title,
        "text": text_body or "（页面无可见文本）",
        "meta": {
            "host": host,
            "chars": len(text_body),
            "truncated": truncated,
        },
    }


def resolve_tavily_api_key() -> str:
    env = os.environ.get("TAVILY_API_KEY", "").strip()
    if env:
        return env
    try:
        from components.ai.deepseek_config_store import (
            TAVILY_API_KEY_KEY,
            load_deepseek_config,
        )

        cfg = load_deepseek_config()
        return str(cfg.get(TAVILY_API_KEY_KEY) or "").strip()
    except Exception:
        return ""


def _format_search_text(query: str, results: list[dict[str, str]]) -> str:
    lines = [f"搜索：{query}", ""]
    for i, item in enumerate(results, start=1):
        lines.append(f"{i}. {item.get('title') or ''}")
        lines.append(f"   {item.get('url') or ''}")
        snip = str(item.get("snippet") or "").strip()
        if snip:
            lines.append(f"   {snip}")
        lines.append("")
    return "\n".join(lines).strip()


def _web_search_tavily(query: str, *, max_results: int, api_key: str) -> dict[str, Any]:
    data = _http_post_json(
        "https://api.tavily.com/search",
        {
            "api_key": api_key,
            "query": query,
            "max_results": max_results,
            "include_answer": False,
            "search_depth": "basic",
        },
        timeout_sec=FETCH_TIMEOUT_SEC,
    )
    results: list[dict[str, str]] = []
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        snippet = str(item.get("content") or item.get("snippet") or "").strip()
        if not url:
            continue
        results.append({"title": title or url, "url": url, "snippet": snippet[:400]})
        if len(results) >= max_results:
            break
    return {
        "ok": True,
        "tool": "web_search",
        "query": query,
        "results": results,
        "text": _format_search_text(query, results),
        "meta": {"provider": "tavily", "count": len(results)},
    }


def _web_search_bing(query: str, *, max_results: int) -> dict[str, Any]:
    q = urllib.parse.quote_plus(query)
    url = f"https://www.bing.com/search?q={q}&setlang=zh-Hans&cc=CN"
    raw, _final = _http_get(url, timeout_sec=FETCH_TIMEOUT_SEC)
    page = _decode_body(raw)
    results: list[dict[str, str]] = []
    blocks = re.findall(
        r'<li[^>]*class="[^"]*b_algo[^"]*"[^>]*>(.*?)</li>',
        page,
        re.I | re.S,
    )
    for block in blocks:
        m = re.search(
            r'<h2[^>]*>\s*<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>',
            block,
            re.I | re.S,
        )
        if not m:
            m = re.search(
                r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>',
                block,
                re.I | re.S,
            )
        if not m:
            continue
        href = html_lib.unescape(m.group(1).strip())
        if "bing.com" in urllib.parse.urlparse(href).netloc.lower():
            continue
        title = re.sub(r"<[^>]+>", "", html_lib.unescape(m.group(2)))
        title = re.sub(r"\s+", " ", title).strip()
        snippet = ""
        cap = re.search(
            r'class="(?:b_lineclamp\d*|b_caption|b_algoSlug)"[^>]*>(.*?)</(?:p|div)',
            block,
            re.I | re.S,
        )
        if cap:
            snippet = re.sub(r"<[^>]+>", "", html_lib.unescape(cap.group(1)))
            snippet = re.sub(r"\s+", " ", snippet).strip()
        if not href.startswith("http"):
            continue
        results.append(
            {"title": title or href, "url": href, "snippet": snippet[:400]}
        )
        if len(results) >= max_results:
            break
    return {
        "ok": True,
        "tool": "web_search",
        "query": query,
        "results": results,
        "text": _format_search_text(query, results)
        if results
        else f"未找到与「{query}」相关的结果",
        "meta": {"provider": "bing", "count": len(results)},
    }


def _web_search_duckduckgo(query: str, *, max_results: int) -> dict[str, Any]:
    q = urllib.parse.quote_plus(query)
    url = f"https://html.duckduckgo.com/html/?q={q}"
    raw, _final = _http_get(url, timeout_sec=min(12.0, FETCH_TIMEOUT_SEC))
    page = _decode_body(raw)
    results: list[dict[str, str]] = []

    def _unwrap_ddg_href(href: str) -> str:
        href = html_lib.unescape(href.strip())
        uddg = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg")
        if uddg:
            return urllib.parse.unquote(uddg[0])
        return href

    for m in re.finditer(
        r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>'
        r'.*?class="result__snippet"[^>]*>(.*?)</(?:a|td|div)',
        page,
        re.I | re.S,
    ):
        href = _unwrap_ddg_href(m.group(1))
        title = re.sub(r"<[^>]+>", "", html_lib.unescape(m.group(2))).strip()
        snippet = re.sub(r"<[^>]+>", "", html_lib.unescape(m.group(3))).strip()
        if not href.startswith("http"):
            continue
        results.append(
            {"title": title or href, "url": href, "snippet": snippet[:400]}
        )
        if len(results) >= max_results:
            break
    if not results:
        for m in re.finditer(
            r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            page,
            re.I | re.S,
        ):
            href = _unwrap_ddg_href(m.group(1))
            title = re.sub(r"<[^>]+>", "", html_lib.unescape(m.group(2))).strip()
            if not href.startswith("http"):
                continue
            results.append({"title": title or href, "url": href, "snippet": ""})
            if len(results) >= max_results:
                break
    return {
        "ok": True,
        "tool": "web_search",
        "query": query,
        "results": results,
        "text": _format_search_text(query, results)
        if results
        else f"未找到与「{query}」相关的结果",
        "meta": {"provider": "duckduckgo", "count": len(results)},
    }


def _is_network_failure(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    if isinstance(exc, urllib.error.URLError):
        return True
    if isinstance(exc, OSError):
        return True
    return False


def _search_error(query: str, errors: list[str]) -> dict[str, Any]:
    detail = "；".join(errors[-3:]) if errors else "未知错误"
    return {
        "ok": False,
        "tool": "web_search",
        "error": (
            f"联网搜索失败：{detail}。"
            "宿主已内置 web_search/fetch_url，无需「联网插件」。"
            "请稍后重试，或换可访问的站点用 fetch_url 抓取。"
        ),
        "query": query,
        "results": [],
        "text": "",
        "meta": {"provider": "none", "count": 0, "errors": errors},
    }


def web_search(
    query: str,
    *,
    max_results: int = WEB_SEARCH_DEFAULT_RESULTS,
) -> dict[str, Any]:
    q = str(query or "").strip()
    if not q:
        return {"ok": False, "tool": "web_search", "error": "缺少 query", "query": ""}
    try:
        n = int(max_results)
    except (TypeError, ValueError):
        n = WEB_SEARCH_DEFAULT_RESULTS
    n = max(1, min(n, WEB_SEARCH_MAX_RESULTS_CAP))
    api_key = resolve_tavily_api_key()
    errors: list[str] = []

    # 优先 Tavily；否则 Bing（国内更可达）→ DuckDuckGo 兜底
    providers: list[tuple[str, Any]] = []
    if api_key:
        providers.append(
            ("tavily", lambda: _web_search_tavily(q, max_results=n, api_key=api_key))
        )
    providers.append(("bing", lambda: _web_search_bing(q, max_results=n)))
    providers.append(("duckduckgo", lambda: _web_search_duckduckgo(q, max_results=n)))

    for name, fn in providers:
        try:
            result = fn()
            if result.get("ok") and (result.get("results") or []):
                return result
            if result.get("ok") and not result.get("results"):
                # 空结果也算成功（解析通了），直接返回
                return result
            errors.append(f"{name}: {result.get('error') or '无结果'}")
        except Exception as exc:  # noqa: BLE001 — 多源回退
            if _is_network_failure(exc):
                errors.append(f"{name}: 网络不可达/超时")
            else:
                errors.append(f"{name}: {exc}")
            continue
    return _search_error(q, errors)
