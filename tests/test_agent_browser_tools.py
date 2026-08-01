"""浏览器 Agent 工具、Ask 拦截、ToolsPanel 门面（stub）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PyQt6.QtWidgets import QApplication

from components.test_mgmt.test_mgmt_agent_tools import (
    ASK_BLOCKED_TOOLS,
    BROWSER_UI_TOOLS,
    READONLY_PARALLEL_TOOLS,
    execute_tool,
    parse_tool_calls,
)
from components.test_mgmt.test_mgmt_playwright import playwright_status, run_playwright_e2e
from components.test_mgmt.test_mgmt_web_browser import (
    eval_expression_rejected,
    normalize_http_url,
    resolve_target_selector,
    _click_selector_js,
    _type_selector_js,
    _visible_wait_js,
    _JS_HIT_HELPERS,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_normalize_http_url():
    assert normalize_http_url("example.com") == "https://example.com"
    assert normalize_http_url("https://a.test/x") == "https://a.test/x"
    assert normalize_http_url("javascript:alert(1)") is None
    assert normalize_http_url("file:///c:/x") is None


def test_resolve_target_selector_prefers_ref():
    assert resolve_target_selector(selector="#x", ref="e3") == '[data-tm-ref="e3"]'
    assert resolve_target_selector(selector="button.go", ref="") == "button.go"
    assert resolve_target_selector(selector="", ref="") is None


def test_browser_tools_in_schemas_and_ask_block():
    new_tools = (
        "browser_scroll",
        "browser_press_key",
        "browser_select_option",
        "browser_hover",
        "browser_navigate_history",
        "browser_fill",
    )
    for tool in new_tools:
        assert tool in BROWSER_UI_TOOLS
        assert tool in ASK_BLOCKED_TOOLS
    assert "browser_navigate" in BROWSER_UI_TOOLS
    assert "browser_screenshot" in BROWSER_UI_TOOLS
    assert "browser_cookies_export" in BROWSER_UI_TOOLS
    assert "browser_cookies_import" in BROWSER_UI_TOOLS
    assert "browser_eval" in BROWSER_UI_TOOLS
    assert "browser_screenshot" in READONLY_PARALLEL_TOOLS
    assert "browser_cookies_export" in READONLY_PARALLEL_TOOLS
    assert "browser_screenshot" not in ASK_BLOCKED_TOOLS
    assert "browser_cookies_export" not in ASK_BLOCKED_TOOLS
    assert "browser_click" in ASK_BLOCKED_TOOLS
    assert "browser_type" in ASK_BLOCKED_TOOLS
    assert "browser_fill" in ASK_BLOCKED_TOOLS
    assert "browser_scroll" in ASK_BLOCKED_TOOLS
    assert "browser_press_key" in ASK_BLOCKED_TOOLS
    assert "browser_select_option" in ASK_BLOCKED_TOOLS
    assert "browser_hover" in ASK_BLOCKED_TOOLS
    assert "browser_navigate_history" in ASK_BLOCKED_TOOLS
    assert "browser_cookies_import" in ASK_BLOCKED_TOOLS
    assert "browser_eval" in ASK_BLOCKED_TOOLS
    assert "e2e_run" in ASK_BLOCKED_TOOLS
    assert "e2e_from_trace" in ASK_BLOCKED_TOOLS
    assert "browser_navigate" not in ASK_BLOCKED_TOOLS
    assert "browser_snapshot" not in ASK_BLOCKED_TOOLS


def test_eval_expression_soft_reject():
    assert eval_expression_rejected("document.title") is None
    assert eval_expression_rejected("1+1") is None
    err = eval_expression_rejected("fetch('https://x')")
    assert err and "软拦截" in err
    assert eval_expression_rejected("eval(x)") is not None
    assert eval_expression_rejected("new Function('return 1')") is not None


def test_browser_ask_mode_blocks_new_interaction_tools():
    blocked = (
        "browser_scroll",
        "browser_press_key",
        "browser_select_option",
        "browser_hover",
        "browser_navigate_history",
        "browser_fill",
    )
    for tool in blocked:
        args = {"key": "Enter"} if tool == "browser_press_key" else (
            {"text": "x"} if tool == "browser_fill" else (
                {"action": "back"} if tool == "browser_navigate_history" else (
                    {"selector": "#x"} if tool != "browser_scroll" else {"delta_y": 100}
                )
            )
        )
        r = execute_tool(
            tool,
            args,
            project_root=None,
            ask_mode=True,
            browser_runner=lambda a, args: {"ok": True, "tool": a},
        )
        assert r["ok"] is False, tool
        assert "Ask" in str(r.get("error") or ""), tool


def test_browser_ask_mode_blocks_click():
    r = execute_tool(
        "browser_click",
        {"selector": "button"},
        project_root=None,
        ask_mode=True,
        browser_runner=lambda a, args: {"ok": True, "tool": a},
    )
    assert r["ok"] is False
    assert "Ask" in str(r.get("error") or "")


def test_browser_ask_mode_blocks_import_and_eval():
    r = execute_tool(
        "browser_cookies_import",
        {"path": "output/browser/cookies_x.json"},
        project_root=None,
        ask_mode=True,
        browser_runner=lambda a, args: {"ok": True, "tool": a},
    )
    assert r["ok"] is False
    assert "Ask" in str(r.get("error") or "")

    r2 = execute_tool(
        "browser_eval",
        {"expression": "1+1"},
        project_root=None,
        ask_mode=True,
        browser_runner=lambda a, args: {"ok": True, "tool": a, "value": 2},
    )
    assert r2["ok"] is False
    assert "Ask" in str(r2.get("error") or "")


def test_browser_ask_mode_allows_screenshot():
    r = execute_tool(
        "browser_screenshot",
        {},
        project_root=None,
        ask_mode=True,
        browser_runner=lambda a, args: {
            "ok": True,
            "tool": a,
            "path": "/tmp/shot.png",
        },
    )
    assert r["ok"] is True
    assert r.get("path") == "/tmp/shot.png"


def test_browser_ask_mode_allows_cookies_export():
    r = execute_tool(
        "browser_cookies_export",
        {},
        project_root=None,
        ask_mode=True,
        browser_runner=lambda a, args: {
            "ok": True,
            "tool": a,
            "path": "/tmp/cookies.json",
            "count": 1,
        },
    )
    assert r["ok"] is True
    assert "cookies" in str(r.get("path") or "")


def test_browser_runner_wiring_new_tools():
    calls: list[tuple[str, dict]] = []

    def runner(action: str, args: dict[str, Any]) -> dict[str, Any]:
        calls.append((action, args))
        return {"ok": True, "tool": action, "url": "https://example.com"}

    for tool, args in (
        ("browser_scroll", {"delta_y": 200}),
        ("browser_press_key", {"key": "Enter"}),
        ("browser_select_option", {"selector": "select", "label": "A"}),
        ("browser_hover", {"ref": "e1"}),
        ("browser_navigate_history", {"action": "reload"}),
        ("browser_fill", {"ref": "e3", "text": "hi"}),
    ):
        r = execute_tool(
            tool, args, project_root=None, ask_mode=False, browser_runner=runner
        )
        assert r["ok"] is True, tool
    assert {c[0] for c in calls} == {
        "browser_scroll",
        "browser_press_key",
        "browser_select_option",
        "browser_hover",
        "browser_navigate_history",
        "browser_fill",
    }


def test_browser_runner_wiring():
    calls: list[tuple[str, dict]] = []

    def runner(action: str, args: dict[str, Any]) -> dict[str, Any]:
        calls.append((action, args))
        return {"ok": True, "tool": action, "text": "ok", "url": "https://example.com"}

    r = execute_tool(
        "browser_navigate",
        {"url": "https://example.com"},
        project_root=None,
        ask_mode=False,
        browser_runner=runner,
    )
    assert r["ok"] is True
    assert calls and calls[0][0] == "browser_navigate"

    r2 = execute_tool(
        "browser_snapshot",
        {},
        project_root=None,
        browser_runner=runner,
    )
    assert r2["ok"] is True


def test_browser_without_runner():
    r = execute_tool("browser_navigate", {"url": "https://x.test"}, project_root=None)
    assert r["ok"] is False
    assert "未接线" in str(r.get("error") or "")


def test_parse_browser_tool_call():
    text = (
        '<tool_call>\n'
        '{"name":"browser_click","arguments":{"selector":"#go"}}\n'
        "</tool_call>"
    )
    calls = parse_tool_calls(text)
    assert len(calls) == 1
    assert calls[0]["name"] == "browser_click"


class _StubBrowser:
    def __init__(self) -> None:
        self.url = ""
        self.available = True
        self.last_click: dict[str, Any] = {}
        self.last_type: dict[str, Any] = {}
        self.last_wait: dict[str, Any] = {}
        self.last_navigate: dict[str, Any] = {}
        self.last_screenshot: str = ""
        self.last_snapshot: dict[str, Any] = {}
        self.last_export: dict[str, Any] = {}
        self.last_import: dict[str, Any] = {}
        self.last_eval: dict[str, Any] = {}
        self.last_scroll: dict[str, Any] = {}
        self.last_press_key: dict[str, Any] = {}
        self.last_select: dict[str, Any] = {}
        self.last_hover: dict[str, Any] = {}
        self.last_history: dict[str, Any] = {}
        self.last_fill: dict[str, Any] = {}
        self.frame_cross_origin = False
        self.shutdown_called = False

    def is_available(self) -> bool:
        return self.available

    def shutdown(self) -> None:
        self.shutdown_called = True
        self.available = False

    def current_url(self) -> str:
        return self.url

    def navigate(
        self,
        url: str,
        *,
        wait: bool = True,
        timeout_ms: int = 30000,
        wait_until: str = "load",
    ) -> dict:
        self.last_navigate = {
            "url": url,
            "wait": wait,
            "timeout_ms": timeout_ms,
            "wait_until": wait_until,
        }
        self.url = url if url.startswith("http") else "https://" + url
        self._load_ok = True
        return {
            "ok": True,
            "url": self.url,
            "loaded": True,
            "wait_until": wait_until,
            "error": "",
        }

    def wait_loaded(self, *, timeout_ms: int = 30000) -> bool:
        return True

    def _wait_ready_state(self, *, timeout_ms: int = 30000) -> bool:
        return True

    def _settle_ms(self, ms: int) -> None:
        return None

    def snapshot_text(
        self, *, max_chars: int = 8000, frame_selector: str = ""
    ) -> dict:
        self.last_snapshot = {
            "mode": "text",
            "max_chars": max_chars,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {
                "ok": False,
                "error": "跨域 iframe 不可访问",
                "url": self.url,
                "text": "",
                "frame_selector": frame_selector,
            }
        return {
            "ok": True,
            "url": self.url,
            "text": "Hello Stub",
            "chars": 10,
            "error": "",
            "frame_selector": frame_selector,
        }

    def snapshot_elements(
        self, *, max_elements: int = 80, frame_selector: str = ""
    ) -> dict:
        self.last_snapshot = {
            "mode": "elements",
            "max_elements": max_elements,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {
                "ok": False,
                "error": "跨域 iframe 不可访问",
                "url": self.url,
                "elements": [],
                "text": "",
                "frame_selector": frame_selector,
            }
        elements = [
            {
                "ref": "e1",
                "role": "link",
                "name": "Home",
                "selector": "a#home",
            },
            {
                "ref": "e2",
                "role": "button",
                "name": "Submit",
                "selector": "button.submit",
            },
        ][: max(1, int(max_elements))]
        lines = [f"URL: {self.url}", f"可交互元素（{len(elements)}）："]
        for el in elements:
            lines.append(f"  [{el['ref']}] {el['role']} «{el['name']}»")
        return {
            "ok": True,
            "url": self.url,
            "elements": elements,
            "text": "\n".join(lines),
            "count": len(elements),
            "error": "",
            "frame_selector": frame_selector,
        }

    def screenshot(self, save_path: str) -> dict:
        self.last_screenshot = save_path
        path = Path(save_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x89PNG\r\n\x1a\nstub")
        return {"ok": True, "path": save_path, "url": self.url, "error": ""}

    def click_selector(
        self, css: str = "", *, ref: str = "", frame_selector: str = ""
    ) -> dict:
        from components.test_mgmt.test_mgmt_web_browser import resolve_target_selector

        sel = resolve_target_selector(selector=css, ref=ref)
        self.last_click = {
            "css": css,
            "ref": ref,
            "selector": sel,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {
                "ok": False,
                "error": "跨域 iframe 不可访问",
                "frame_selector": frame_selector,
            }
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        return {
            "ok": True,
            "tag": "button",
            "error": "",
            "selector": sel,
            "ref": ref,
            "frame_selector": frame_selector,
        }

    def type_selector(
        self,
        css: str = "",
        text: str = "",
        *,
        clear: bool = True,
        ref: str = "",
        frame_selector: str = "",
    ) -> dict:
        from components.test_mgmt.test_mgmt_web_browser import resolve_target_selector

        sel = resolve_target_selector(selector=css, ref=ref)
        self.last_type = {
            "css": css,
            "ref": ref,
            "text": text,
            "clear": clear,
            "selector": sel,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {
                "ok": False,
                "error": "跨域 iframe 不可访问",
                "frame_selector": frame_selector,
            }
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        return {
            "ok": True,
            "tag": "input",
            "error": "",
            "selector": sel,
            "ref": ref,
            "frame_selector": frame_selector,
        }

    def wait_selector(
        self,
        css: str = "",
        *,
        ref: str = "",
        state: str = "visible",
        text: str = "",
        timeout_ms: int = 10000,
        interval_ms: int = 200,
        frame_selector: str = "",
    ) -> dict:
        self.last_wait = {
            "css": css,
            "ref": ref,
            "state": state,
            "text": text,
            "timeout_ms": timeout_ms,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {
                "ok": False,
                "error": "跨域 iframe 不可访问",
                "state": state,
                "selector": css,
                "url": self.url,
                "frame_selector": frame_selector,
            }
        return {
            "ok": True,
            "selector": css or (f'[data-tm-ref="{ref}"]' if ref else ""),
            "state": state,
            "url": self.url,
            "frame_selector": frame_selector,
        }

    def export_cookies(self, save_path: str, *, domain_filter: str = "") -> dict:
        self.last_export = {"path": save_path, "domain_filter": domain_filter}
        path = Path(save_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "url": self.url,
            "cookies": [
                {
                    "name": "sid",
                    "value": "abc",
                    "domain": "example.com",
                    "path": "/",
                    "secure": True,
                    "httpOnly": True,
                    "expirationDate": "",
                }
            ],
        }
        path.write_text(
            __import__("json").dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {
            "ok": True,
            "path": save_path,
            "url": self.url,
            "count": 1,
            "cookies": payload["cookies"],
            "error": "",
            "text": f"已导出 1 条 Cookie → `{save_path}`",
        }

    def import_cookies(self, source, *, reload: bool = True) -> dict:
        self.last_import = {"source": source, "reload": reload}
        return {
            "ok": True,
            "count": 1,
            "url": self.url,
            "error": "",
            "text": "已导入 1 条 Cookie",
        }

    def eval_js(
        self,
        expression: str,
        *,
        timeout_ms: int = 8000,
        max_chars: int = 12000,
    ) -> dict:
        from components.test_mgmt.test_mgmt_web_browser import eval_expression_rejected

        self.last_eval = {
            "expression": expression,
            "timeout_ms": timeout_ms,
            "max_chars": max_chars,
        }
        rejected = eval_expression_rejected(expression)
        if rejected:
            return {"ok": False, "error": rejected, "value": None}
        return {
            "ok": True,
            "value": "stub",
            "chars": 4,
            "truncated": False,
            "error": "",
            "text": '"stub"',
        }

    def scroll_target(
        self,
        css: str = "",
        *,
        ref: str = "",
        delta_y: int = 0,
        to: str = "",
        frame_selector: str = "",
    ) -> dict:
        from components.test_mgmt.test_mgmt_web_browser import resolve_target_selector

        sel = resolve_target_selector(selector=css, ref=ref)
        self.last_scroll = {
            "css": css,
            "ref": ref,
            "delta_y": delta_y,
            "to": to,
            "selector": sel,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {"ok": False, "error": "跨域 iframe 不可访问"}
        if not sel and to == "into_view":
            return {"ok": False, "error": "into_view 需要 selector 或 ref"}
        if not sel and not to and delta_y == 0:
            return {"ok": False, "error": "缺少 delta_y 或 to"}
        return {
            "ok": True,
            "scope": "element" if sel else "window",
            "selector": sel or "",
            "error": "",
        }

    def press_key_target(
        self,
        key: str = "",
        *,
        modifiers=None,
        css: str = "",
        ref: str = "",
        frame_selector: str = "",
    ) -> dict:
        from components.test_mgmt.test_mgmt_web_browser import resolve_target_selector

        sel = resolve_target_selector(selector=css, ref=ref)
        self.last_press_key = {
            "key": key,
            "modifiers": modifiers,
            "css": css,
            "ref": ref,
            "selector": sel,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {"ok": False, "error": "跨域 iframe 不可访问"}
        if not str(key or "").strip():
            return {"ok": False, "error": "缺少 key"}
        return {"ok": True, "key": key, "method": "js", "error": ""}

    def select_option_target(
        self,
        css: str = "",
        *,
        ref: str = "",
        value: str = "",
        label: str = "",
        index: int | None = None,
        frame_selector: str = "",
    ) -> dict:
        from components.test_mgmt.test_mgmt_web_browser import resolve_target_selector

        sel = resolve_target_selector(selector=css, ref=ref)
        self.last_select = {
            "css": css,
            "ref": ref,
            "value": value,
            "label": label,
            "index": index,
            "selector": sel,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {"ok": False, "error": "跨域 iframe 不可访问"}
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        return {
            "ok": True,
            "value": value or "stub",
            "label": label or "stub",
            "index": index if index is not None else 0,
            "error": "",
        }

    def hover_target(
        self,
        css: str = "",
        *,
        ref: str = "",
        frame_selector: str = "",
    ) -> dict:
        from components.test_mgmt.test_mgmt_web_browser import resolve_target_selector

        sel = resolve_target_selector(selector=css, ref=ref)
        self.last_hover = {
            "css": css,
            "ref": ref,
            "selector": sel,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {"ok": False, "error": "跨域 iframe 不可访问"}
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        return {"ok": True, "hitMatches": True, "error": ""}

    def fill_selector(
        self,
        css: str = "",
        text: str = "",
        *,
        clear: bool = True,
        ref: str = "",
        frame_selector: str = "",
    ) -> dict:
        from components.test_mgmt.test_mgmt_web_browser import resolve_target_selector

        sel = resolve_target_selector(selector=css, ref=ref)
        self.last_fill = {
            "css": css,
            "ref": ref,
            "text": text,
            "clear": clear,
            "selector": sel,
            "frame_selector": frame_selector,
        }
        if frame_selector and self.frame_cross_origin:
            return {"ok": False, "error": "跨域 iframe 不可访问"}
        if not sel:
            return {"ok": False, "error": "缺少 selector 或 ref"}
        return {
            "ok": True,
            "value_after": text,
            "value_matches": True,
            "error": "",
        }

    def navigate_history(
        self,
        action: str = "back",
        *,
        wait: bool = True,
        timeout_ms: int = 30_000,
    ) -> dict:
        self.last_history = {
            "action": action,
            "wait": wait,
            "timeout_ms": timeout_ms,
        }
        return {"ok": True, "action": action, "url": self.url, "error": ""}


def _patch_browser(
    panel, monkeypatch, stub: _StubBrowser, *, tab: int = 0, title: str = "浏览器"
):
    monkeypatch.setattr(
        panel,
        "_resolve_browser_tab",
        lambda t=None: {
            "browser": stub,
            "tab": tab,
            "tab_title": title,
            "error": "",
        },
    )
    monkeypatch.setattr(panel, "ensure_browser_tab", lambda t=None: stub)
    monkeypatch.setattr(
        panel,
        "list_browser_tabs",
        lambda: [
            {"index": 0, "title": title, "active": True, "url": stub.url},
        ],
    )


def test_tools_panel_run_browser_action(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    stub = _StubBrowser()
    _patch_browser(panel, monkeypatch, stub)
    r = panel.run_browser_action("browser_navigate", {"url": "https://example.com"})
    assert r["ok"] is True
    assert "example.com" in str(r.get("url") or "")
    r2 = panel.run_browser_action("browser_snapshot", {})
    assert r2["ok"] is True
    assert "Hello Stub" in str(r2.get("text") or "")
    r3 = panel.run_browser_action("browser_click", {"selector": "#x"})
    assert r3["ok"] is True
    panel.close()


def test_tools_panel_new_browser_actions(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    stub = _StubBrowser()
    stub.url = "https://example.com/page"
    _patch_browser(panel, monkeypatch, stub)

    r_scroll = panel.run_browser_action("browser_scroll", {"delta_y": 300})
    assert r_scroll["ok"] is True
    assert stub.last_scroll.get("delta_y") == 300

    r_key = panel.run_browser_action(
        "browser_press_key", {"key": "Tab", "ref": "e2"}
    )
    assert r_key["ok"] is True
    assert stub.last_press_key.get("key") == "Tab"
    assert stub.last_press_key.get("ref") == "e2"

    r_sel = panel.run_browser_action(
        "browser_select_option",
        {"selector": "select#x", "value": "cn"},
    )
    assert r_sel["ok"] is True
    assert stub.last_select.get("value") == "cn"

    r_hover = panel.run_browser_action("browser_hover", {"selector": ".menu"})
    assert r_hover["ok"] is True
    assert stub.last_hover.get("css") == ".menu"

    r_hist = panel.run_browser_action(
        "browser_navigate_history", {"action": "back"}
    )
    assert r_hist["ok"] is True
    assert stub.last_history.get("action") == "back"

    r_fill = panel.run_browser_action(
        "browser_fill", {"ref": "e5", "text": "content"}
    )
    assert r_fill["ok"] is True
    assert stub.last_fill.get("text") == "content"
    assert r_fill.get("value_after") == "content"

    panel.close()


def test_tools_panel_screenshot_path(qapp, monkeypatch, tmp_path: Path):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    panel.set_project_path(str(tmp_path))
    stub = _StubBrowser()
    _patch_browser(panel, monkeypatch, stub)
    r = panel.run_browser_action("browser_screenshot", {})
    assert r["ok"] is True
    path = Path(str(r.get("path") or ""))
    assert path.is_file()
    assert "output" in path.parts
    assert "browser" in path.parts
    assert path.name.startswith("screenshot_")
    assert path.suffix == ".png"
    panel.close()


def test_tools_panel_snapshot_elements(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    stub = _StubBrowser()
    stub.url = "https://example.com"
    _patch_browser(panel, monkeypatch, stub)
    r = panel.run_browser_action("browser_snapshot", {"mode": "elements"})
    assert r["ok"] is True
    assert r.get("mode") == "elements"
    elements = r.get("elements") or []
    assert len(elements) >= 2
    assert elements[0]["ref"] == "e1"
    assert "[e1]" in str(r.get("text") or "")
    assert "Home" in str(r.get("text") or "")
    panel.close()


def test_tools_panel_click_by_ref(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    stub = _StubBrowser()
    _patch_browser(panel, monkeypatch, stub)
    r = panel.run_browser_action("browser_click", {"ref": "e2"})
    assert r["ok"] is True
    assert stub.last_click.get("ref") == "e2"
    assert 'data-tm-ref="e2"' in str(stub.last_click.get("selector") or "")
    panel.close()


def test_tools_panel_wait_state_routing(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    stub = _StubBrowser()
    _patch_browser(panel, monkeypatch, stub)

    r = panel.run_browser_action(
        "browser_wait",
        {"state": "text", "text": "Ready", "timeout_ms": 1000},
    )
    assert r["ok"] is True
    assert stub.last_wait.get("state") == "text"
    assert stub.last_wait.get("text") == "Ready"

    r2 = panel.run_browser_action(
        "browser_wait",
        {"selector": "#x", "state": "hidden"},
    )
    assert r2["ok"] is True
    assert stub.last_wait.get("state") == "hidden"

    r3 = panel.run_browser_action(
        "browser_navigate",
        {"url": "https://example.com", "wait_until": "networkidle"},
    )
    assert r3["ok"] is True
    assert stub.last_navigate.get("wait_until") == "networkidle"
    panel.close()


def test_timeline_screenshot_labels():
    from components.test_mgmt.test_mgmt_timeline import (
        default_step_title,
        format_tool_running_summary,
        format_tool_result_body,
        tool_badge_label,
    )

    assert default_step_title("browser_screenshot") == "页面截图"
    assert tool_badge_label("browser_screenshot") == "SHOT"
    assert "截图" in format_tool_running_summary("browser_screenshot", {})
    assert default_step_title("browser_cookies_export") == "导出 Cookie"
    assert tool_badge_label("browser_cookies_export") == "COOKIE"
    assert default_step_title("browser_eval") == "页面脚本"
    assert tool_badge_label("browser_eval") == "EVAL"
    assert default_step_title("browser_fill") == "页面填充"
    assert default_step_title("browser_scroll") == "页面滚动"
    assert default_step_title("browser_press_key") == "页面按键"
    assert default_step_title("browser_select_option") == "下拉选择"
    assert default_step_title("browser_hover") == "页面悬停"
    assert default_step_title("browser_navigate_history") == "历史导航"
    assert default_step_title("e2e_from_trace") == "生成 E2E 脚本"
    assert tool_badge_label("e2e_from_trace") == "E2E"


def test_js_hit_helpers_generic_no_baidu_hardcodes():
    assert "pointer-events" in _JS_HIT_HELPERS
    assert "__tmTryClearOverlay" in _JS_HIT_HELPERS
    assert "s_ipt_wr" not in _JS_HIT_HELPERS
    assert 'input#kw' not in _JS_HIT_HELPERS
    assert 'name="wd"' not in _JS_HIT_HELPERS


def test_type_and_click_js_use_unified_hit_test():
    frame = "var doc=document,win=window;"
    type_js = _type_selector_js(
        frame_prelude=frame,
        selector_js='"#q"',
        text_js='"hi"',
        clear=True,
    )
    click_js = _click_selector_js(frame_prelude=frame, selector_js='"#go"')
    for js in (type_js, click_js):
        assert "scrollIntoView" in js
        assert "__tmCenterHit" in js
        assert "display','none'" not in js
        assert "pointer-events" in js
    assert "valueAfter" in type_js
    assert "url_changed" in click_js
    assert "activeElement" in click_js


def test_visible_wait_js_playwright_like():
    frame = "var doc=document,win=window;"
    js = _visible_wait_js(frame_prelude=frame, selector_js='"#x"')
    assert "__tmIsVis" in js
    assert "__tmCenterHit" in js
    assert "querySelector" in js


def test_timeline_browser_type_shows_verification_fields():
    from components.test_mgmt.test_mgmt_timeline import format_tool_result_body

    body = format_tool_result_body(
        "browser_type",
        {
            "ok": False,
            "value_after": "partial",
            "value_matches": False,
            "hit_ok": False,
            "wanted": "hello",
            "probe": {
                "placeholder": "Search",
                "hitTarget": {"tag": "span", "id": "overlay", "text": "hot"},
            },
            "error": "输入未生效",
        },
    )
    assert "value_after: 'partial'" in body
    assert "value_matches: False" in body
    assert "hit_ok: False" in body
    assert "placeholder: Search" in body
    assert "span" in body


def test_agent_tools_prompts_phase2_fields():
    from components.test_mgmt.test_mgmt_agent_tools import AGENT_TOOLS_SYSTEM_EXTRA

    assert "value_after" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "hit_ok" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "networkidle" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "quiet" in AGENT_TOOLS_SYSTEM_EXTRA.lower() or "短" in AGENT_TOOLS_SYSTEM_EXTRA
    assert "hitTarget" in AGENT_TOOLS_SYSTEM_EXTRA


def test_tools_panel_tab_targeting(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    stub0 = _StubBrowser()
    stub0.url = "https://a.test"
    stub1 = _StubBrowser()
    stub1.url = "https://b.test"

    # Simulate two browser tabs without WebEngine
    panel._kinds = [
        TestMgmtToolsPanel._KIND_FILE,
        TestMgmtToolsPanel._KIND_BROWSER,
        TestMgmtToolsPanel._KIND_BROWSER,
    ]
    panel._content_widgets = [object(), stub0, stub1]  # type: ignore[list-item]
    panel.tab_pages = [
        {"title": "文件"},
        {"title": "浏览器"},
        {"title": "浏览器 2"},
    ]
    panel.active_tab_index = 1
    panel.tabs = [object(), object(), object()]  # type: ignore[list-item]

    monkeypatch.setattr(panel, "_activate_tab", lambda idx: setattr(panel, "active_tab_index", idx))

    tabs = panel.list_browser_tabs()
    assert len(tabs) == 2
    assert tabs[0]["title"] == "浏览器"
    assert tabs[1]["title"] == "浏览器 2"

    r0 = panel.run_browser_action("browser_snapshot", {"tab": 0})
    assert r0["ok"] is True
    assert r0.get("tab") == 0
    assert "浏览器" in str(r0.get("tab_title") or "")

    r1 = panel.run_browser_action("browser_snapshot", {"tab": 1})
    assert r1["ok"] is True
    assert r1.get("tab") == 1

    r_title = panel.run_browser_action(
        "browser_click", {"tab": "浏览器 2", "selector": "#x"}
    )
    assert r_title["ok"] is True
    assert r_title.get("tab") == 1
    assert stub1.last_click.get("selector")

    # Default uses active browser
    panel.active_tab_index = 2
    r_def = panel.run_browser_action("browser_snapshot", {})
    assert r_def["ok"] is True
    assert r_def.get("tab") == 1

    panel.close()


def test_tools_panel_cookies_export_path(qapp, monkeypatch, tmp_path: Path):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    panel.set_project_path(str(tmp_path))
    stub = _StubBrowser()
    stub.url = "https://example.com"
    _patch_browser(panel, monkeypatch, stub)
    r = panel.run_browser_action("browser_cookies_export", {})
    assert r["ok"] is True
    path = Path(str(r.get("path") or ""))
    assert path.is_file()
    assert "output" in path.parts
    assert "browser" in path.parts
    assert path.name.startswith("cookies_")
    assert path.suffix == ".json"
    panel.close()


def test_tools_panel_frame_selector_cross_origin(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    stub = _StubBrowser()
    stub.frame_cross_origin = True
    _patch_browser(panel, monkeypatch, stub)
    r = panel.run_browser_action(
        "browser_snapshot",
        {"frame_selector": "iframe#remote"},
    )
    assert r["ok"] is False
    assert "跨域" in str(r.get("error") or "")

    r2 = panel.run_browser_action(
        "browser_click",
        {"selector": "button", "frame_selector": "iframe#remote"},
    )
    assert r2["ok"] is False
    assert "跨域" in str(r2.get("error") or "")
    panel.close()


def test_tools_panel_browser_eval_soft_reject(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    stub = _StubBrowser()
    _patch_browser(panel, monkeypatch, stub)
    r = panel.run_browser_action(
        "browser_eval", {"expression": "fetch('/x')"}
    )
    assert r["ok"] is False
    assert "软拦截" in str(r.get("error") or "")

    r2 = panel.run_browser_action(
        "browser_eval", {"expression": "document.title"}
    )
    assert r2["ok"] is True
    assert r2.get("value") == "stub"
    panel.close()


def test_e2e_status_and_missing_script(tmp_path: Path):
    st = playwright_status()
    assert "tool" in st
    # 无 script 时应失败
    r = run_playwright_e2e({}, project_root=tmp_path)
    assert r["ok"] is False
    assert "script" in str(r.get("error") or "").lower() or "缺少" in str(r.get("error") or "")


def test_browser_tab_hard_cap_reuses(qapp, monkeypatch):
    from components.test_mgmt.test_mgmt_tools_panel import (
        MAX_BROWSER_TABS,
        TestMgmtToolsPanel,
    )

    panel = TestMgmtToolsPanel()
    stub0 = _StubBrowser()
    stub0.url = "https://a.test"
    stub1 = _StubBrowser()
    stub1.url = "https://b.test"
    panel._kinds = [
        TestMgmtToolsPanel._KIND_BROWSER,
        TestMgmtToolsPanel._KIND_BROWSER,
    ]
    panel._content_widgets = [stub0, stub1]  # type: ignore[list-item]
    panel.tab_pages = [{"title": "浏览器"}, {"title": "浏览器 2"}]
    panel.active_tab_index = 0
    panel.tabs = [object(), object()]  # type: ignore[list-item]
    monkeypatch.setattr(
        panel, "_activate_tab", lambda idx: setattr(panel, "active_tab_index", idx)
    )
    created: list[str] = []

    def _fail_add(*_a, **_k):
        created.append("x")
        raise AssertionError("must not create a third browser tab")

    monkeypatch.setattr(panel, "_add_tab", _fail_add)

    assert panel._browser_tab_count() == MAX_BROWSER_TABS
    info = panel.open_browser_tab()
    assert info.get("reused") is True
    assert "上限" in str(info.get("message") or "")
    assert not created

    resolved = panel._resolve_browser_tab("new")
    assert resolved.get("browser") is not None
    assert resolved.get("reused") is True or "上限" in str(resolved.get("message") or "")
    assert not created
    panel.close()


def test_first_navigate_opens_with_start_url_no_double_load(qapp, monkeypatch):
    """首次 browser_navigate 应以 start_url 建页并只 wait，不再二次 navigate。"""
    from components.test_mgmt.test_mgmt_tools_panel import TestMgmtToolsPanel

    panel = TestMgmtToolsPanel()
    calls: list[dict] = []
    stub = _StubBrowser()
    stub.url = "https://www.baidu.com/"
    stub._load_ok = True

    def fake_open(*, start_url=None, show_home=True):
        calls.append({"start_url": start_url, "show_home": show_home})
        panel._kinds = [TestMgmtToolsPanel._KIND_BROWSER]
        panel._content_widgets = [stub]  # type: ignore[list-item]
        panel.tab_pages = [{"title": "浏览器"}]
        panel.active_tab_index = 0
        panel.tabs = [object()]  # type: ignore[list-item]
        return {
            "created": True,
            "reused": False,
            "tab": 0,
            "tab_title": "浏览器",
            "message": "",
        }

    monkeypatch.setattr(panel, "open_browser_tab", fake_open)
    monkeypatch.setattr(panel, "_activate_tab", lambda idx: None)

    r = panel.run_browser_action(
        "browser_navigate", {"url": "https://www.baidu.com/"}
    )
    assert r["ok"] is True
    assert calls and calls[0]["start_url"] == "https://www.baidu.com/"
    assert calls[0]["show_home"] is False
    assert stub.last_navigate == {}  # 未二次 navigate
    panel.close()


def test_web_browser_shutdown_disconnects_and_flags(qapp):
    """shutdown 应置位并禁用控件（避免在 pytest 中真实拉起 Chromium）。"""
    from components.test_mgmt import test_mgmt_web_browser as wb
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWidgets import QLineEdit, QPushButton, QWidget

    browser = wb.TestMgmtWebBrowser.__new__(wb.TestMgmtWebBrowser)
    QWidget.__init__(browser)
    browser._load_ok = None
    browser._loading = False
    browser._busy = True
    browser._wait_gen = 3
    browser._shutting_down = False
    browser._profile = None
    browser._wait_loop = type("L", (), {"isRunning": lambda self: False, "quit": lambda self: None})()
    browser._wait_timer = type("T", (), {"stop": lambda self: None})()
    browser._btn_back = QPushButton("←", browser)
    browser._btn_fwd = QPushButton("→", browser)
    browser._btn_reload = QPushButton("↻", browser)
    browser._url = QLineEdit(browser)
    browser._url.returnPressed.connect(lambda: None)

    class _FakeView:
        def __init__(self) -> None:
            self.stopped = False
            self.url_set = None
            self.page_set = object()
            self.deleted = False
            self.urlChanged = type("S", (), {"disconnect": lambda self, *_a, **_k: None})()
            self.loadStarted = self.urlChanged
            self.loadFinished = self.urlChanged

        def stop(self) -> None:
            self.stopped = True

        def setUrl(self, url) -> None:
            self.url_set = url

        def page(self):
            return self.page_set

        def setPage(self, page) -> None:
            self.page_set = page

        def deleteLater(self) -> None:
            self.deleted = True

    view = _FakeView()
    browser._view = view
    browser.shutdown()
    assert browser._shutting_down is True
    assert browser._view is None
    assert browser._busy is False
    assert browser._btn_back.isEnabled() is False
    assert view.stopped is True
    assert isinstance(view.url_set, QUrl)
    assert view.page_set is None
    assert view.deleted is True
    browser.close()


def test_serialize_timeline_strips_write_texts():
    from components.test_mgmt.test_mgmt_timeline import (
        TimelineItem,
        serialize_timeline,
    )

    huge = "x" * 50_000
    items = [
        TimelineItem(
            id="w1",
            kind="step",
            status="done",
            title="写入",
            body="ok " + ("b" * 20_000),
            meta={
                "prev_text": "OLD" * 5000,
                "new_text": "NEW" * 5000,
                "stage_id": "stg1",
                "staged_path": "/tmp/staged",
                "rel_path": "output/a.md",
            },
        ),
        TimelineItem(
            id="a1",
            kind="assistant",
            body=huge,
            meta={},
        ),
    ]
    raw = serialize_timeline(items)
    assert len(raw) == 2
    meta = raw[0]["meta"]
    assert "prev_text" not in meta
    assert "new_text" not in meta
    assert meta.get("stage_id") == "stg1"
    assert meta.get("rel_path") == "output/a.md"
    assert "已截断" in str(raw[0]["body"])
    assert "已截断" in str(raw[1]["body"])
    assert len(raw[1]["body"]) < len(huge)


def test_format_tool_results_truncates_heavy_fields():
    from components.test_mgmt.test_mgmt_agent_tools import format_tool_results_for_model

    results = [
        {
            "ok": True,
            "tool": "shell",
            "stdout": "OUT" * 5000,
            "stderr": "ERR" * 3000,
            "meta": {
                "prev_text": "should-not-appear",
                "new_text": "also-gone",
                "stage_id": "s1",
            },
        },
        {
            "ok": True,
            "tool": "browser_screenshot",
            "text": "data:image/png;base64," + ("A" * 800),
        },
    ]
    msg = format_tool_results_for_model(results)
    assert "should-not-appear" not in msg
    assert "also-gone" not in msg
    assert "stage_id" in msg or "s1" in msg
    assert "已截断" in msg or "omitted" in msg
    assert "OUT" * 5000 not in msg


def test_rotate_output_artifacts_keeps_newest(tmp_path: Path):
    import os

    from components.test_mgmt.test_mgmt_project_fs import rotate_output_artifacts

    d = tmp_path / "output" / "browser"
    d.mkdir(parents=True)
    base = 1_700_000_000
    for i in range(5):
        p = d / f"screenshot_{i}.png"
        p.write_bytes(b"x")
        os.utime(p, (base + i, base + i))
    removed = rotate_output_artifacts(d, pattern="screenshot_*.png", keep=2)
    assert removed == 3
    remaining = {p.name for p in d.glob("screenshot_*.png")}
    assert remaining == {"screenshot_3.png", "screenshot_4.png"}
