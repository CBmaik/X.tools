"""Agent 联网工具：fetch_url / web_search。"""

from __future__ import annotations

from components.test_mgmt.test_mgmt_agent_tools import (
    AGENT_TOOLS_SYSTEM_EXTRA,
    execute_tool,
    parse_tool_calls,
)
from components.test_mgmt.test_mgmt_timeline import (
    format_tool_args_preview,
    format_tool_result_body,
    format_tool_result_summary,
    format_tool_running_summary,
)
from components.test_mgmt import test_mgmt_web_tools as web


def test_web_tools_in_system_prompt():
    assert "`fetch_url`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "`web_search`" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "curl" in AGENT_TOOLS_SYSTEM_EXTRA or "禁止" in AGENT_TOOLS_SYSTEM_EXTRA


def test_parse_fetch_and_search_tool_calls():
    text = """
<tool_call>
{"name":"web_search","arguments":{"query":"IEC 62304","max_results":3}}
</tool_call>
<tool_call>
{"name":"fetch_url","arguments":{"url":"https://example.com/doc","max_chars":1000}}
</tool_call>
"""
    calls = parse_tool_calls(text)
    assert len(calls) == 2
    assert calls[0]["name"] == "web_search"
    assert calls[1]["arguments"]["url"] == "https://example.com/doc"


def test_fetch_url_rejects_bad_scheme():
    r = execute_tool("fetch_url", {"url": "file:///etc/passwd"}, project_root=None)
    assert r["ok"] is False
    assert "http" in str(r.get("error") or "").lower()


def test_fetch_url_rejects_empty():
    r = execute_tool("fetch_url", {"url": "  "}, project_root=None)
    assert r["ok"] is False
    assert "url" in str(r.get("error") or "").lower()


def test_fetch_url_extracts_html(monkeypatch):
    html = b"""<!doctype html><html><head><title>Hello Page</title>
    <script>evil()</script></head><body><p>Visible content here</p></body></html>"""

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def geturl(self):
            return "https://example.com/page"

        def read(self, n=-1):
            if not hasattr(self, "_sent"):
                self._sent = True
                return html
            return b""

    monkeypatch.setattr(
        web.urllib.request,
        "urlopen",
        lambda *a, **k: _Resp(),
    )
    r = execute_tool(
        "fetch_url",
        {"url": "https://example.com/page", "max_chars": 5000},
        project_root=None,
    )
    assert r["ok"] is True
    assert "Visible content" in str(r.get("text") or "")
    assert "evil" not in str(r.get("text") or "")
    assert r.get("title") == "Hello Page"
    assert r.get("meta", {}).get("host") == "example.com"


def test_web_search_bing_parses(monkeypatch):
    page = b"""
    <ol id="b_results">
    <li class="b_algo"><h2><a href="https://example.org/a">Alpha Title</a></h2>
    <p class="b_lineclamp2">Alpha snippet text</p></li>
    <li class="b_algo"><h2><a href="https://example.org/b">Beta Title</a></h2>
    <p class="b_lineclamp2">Beta snippet</p></li>
    </ol>
    """

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def geturl(self):
            return "https://www.bing.com/search"

        def read(self, n=-1):
            if not hasattr(self, "_sent"):
                self._sent = True
                return page
            return b""

    monkeypatch.setattr(web.urllib.request, "urlopen", lambda *a, **k: _Resp())
    monkeypatch.setattr(web, "resolve_tavily_api_key", lambda: "")
    r = execute_tool(
        "web_search",
        {"query": "alpha beta", "max_results": 5},
        project_root=None,
    )
    assert r["ok"] is True
    results = r.get("results") or []
    assert len(results) >= 1
    assert "example.org" in results[0]["url"]
    assert r.get("meta", {}).get("provider") == "bing"


def test_web_search_falls_back_when_bing_fails(monkeypatch):
    import urllib.error

    ddg_page = b"""
    <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa">Alpha</a>
    <a class="result__snippet">snip</a>
    """
    calls = {"n": 0}

    class _Ok:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def geturl(self):
            return "https://html.duckduckgo.com/html/"

        def read(self, n=-1):
            if not hasattr(self, "_sent"):
                self._sent = True
                return ddg_page
            return b""

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "bing.com" in url:
            raise urllib.error.URLError("timed out")
        return _Ok()

    monkeypatch.setattr(web.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(web, "resolve_tavily_api_key", lambda: "")
    r = web.web_search("alpha", max_results=3)
    assert r["ok"] is True
    assert r["meta"]["provider"] == "duckduckgo"
    assert calls["n"] >= 2


def test_web_search_tavily_when_key(monkeypatch):
    payload = {
        "results": [
            {
                "title": "Tavily Hit",
                "url": "https://example.com/t",
                "content": "snippet from tavily",
            }
        ]
    }

    def fake_post(url, data, *, timeout_sec):
        assert "tavily" in url
        return payload

    monkeypatch.setattr(web, "resolve_tavily_api_key", lambda: "tvly-test")
    monkeypatch.setattr(web, "_http_post_json", fake_post)
    r = web.web_search("q", max_results=3)
    assert r["ok"] is True
    assert r["meta"]["provider"] == "tavily"
    assert r["results"][0]["title"] == "Tavily Hit"


def test_web_search_empty_query():
    r = execute_tool("web_search", {"query": ""}, project_root=None)
    assert r["ok"] is False


def test_web_timeline_formatters():
    assert "example.com" in format_tool_args_preview(
        "fetch_url", {"url": "https://example.com/path"}
    )
    assert "IEC" in format_tool_args_preview("web_search", {"query": "IEC 62304"})
    assert "抓取中" in format_tool_running_summary(
        "fetch_url", {"url": "https://a.com"}
    )
    assert "搜索中" in format_tool_running_summary(
        "web_search", {"query": "foo"}
    )
    fetch_ok = {
        "ok": True,
        "tool": "fetch_url",
        "url": "https://example.com",
        "title": "Doc",
        "text": "hello world",
        "meta": {"host": "example.com", "chars": 11, "truncated": False},
    }
    assert "字" in format_tool_result_summary("fetch_url", fetch_ok)
    assert "hello" in format_tool_result_body("fetch_url", fetch_ok)
    search_ok = {
        "ok": True,
        "tool": "web_search",
        "query": "q",
        "results": [{"title": "A", "url": "https://a.com", "snippet": "s"}],
        "meta": {"count": 1, "provider": "bing"},
        "text": "1. A",
    }
    assert "1 条" in format_tool_result_summary("web_search", search_ok)
    assert "https://a.com" in format_tool_result_body("web_search", search_ok)
