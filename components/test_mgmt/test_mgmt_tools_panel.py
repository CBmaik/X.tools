"""测试管理右侧功能容器：页签条（文件 / 浏览器）。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from components.common.floating_menu_style import (
    floating_menu_border_css,
    floating_menu_fill_css,
    floating_menu_item_hover_css,
    floating_menu_radius_px,
    floating_menu_text_css,
)
from components.common.menu_support import install_fusion_menu_style
from components.test_mgmt.test_mgmt_file_browser import TestMgmtFileBrowser
from components.test_mgmt.test_mgmt_plan_panel import TestMgmtPlanPanel
from components.test_mgmt.test_mgmt_project_fs import (
    BROWSER_ARTIFACT_KEEP,
    rotate_output_artifacts,
)
from components.test_mgmt.test_mgmt_terminal_panel import TestMgmtTerminalPanel
from components.test_mgmt.test_mgmt_web_browser import TestMgmtWebBrowser
from utils.design_tokens import radius as token_radius
from utils.style_manager import global_style_manager
from utils.tab_ui_manager import TabUIManager
from utils.theme_styles import apply_themed_style


# Chromium 内存占用高：浏览器页签独立硬上限（与 max_tabs=8 无关）
MAX_BROWSER_TABS = 2


class TestMgmtToolsPanel(QWidget):
    """右侧功能容器：复用 TabUIManager 页签 chrome + 内容栈。"""

    expanded_changed = pyqtSignal(bool)
    terminal_stop_requested = pyqtSignal()

    _KIND_FILE = "file"
    _KIND_BROWSER = "browser"
    _KIND_PLAN = "plan"
    _KIND_TERMINAL = "terminal"
    _TOOLS_WIDTH = 400
    MAX_BROWSER_TABS = MAX_BROWSER_TABS

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        main_window=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TestMgmtToolsPanel")
        # TabUIManager.add_new_tab 使用 parent.parent.width()；无外层时回退到自身
        self.parent = parent if parent is not None else self
        self.main_window = main_window

        self.tabs: list = []
        self.active_tab_index = 0
        self.tab_pages: list = []
        self.close_buttons: list = []
        self.tab_labels: list = []
        self.tab_separators: list = []
        self.status_indicators: list = []
        self.hovered_tab_index = -1
        self._content_widgets: list[QWidget] = []
        self._kinds: list[str] = []
        self._browser_seq = 0
        self._project_path: str | None = None
        self._file_browser: TestMgmtFileBrowser | None = None
        self._plan_panel: TestMgmtPlanPanel | None = None
        self._terminal_panel: TestMgmtTerminalPanel | None = None

        self.tab_ui_manager = TabUIManager(parent=self, tooltip=None)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.top_container = QWidget(self)
        self.top_container.setObjectName("TestMgmtToolsTabBar")
        top_layout = QHBoxLayout(self.top_container)
        top_layout.setContentsMargins(4, 4, 4, 4)
        top_layout.setSpacing(0)

        self.tab_container = QWidget(self.top_container)
        self.tab_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.tab_layout = QHBoxLayout(self.tab_container)
        self.tab_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_layout.setSpacing(0)
        self.tab_layout.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.add_tab_btn = QPushButton("+", self.tab_container)
        self.add_tab_btn.setObjectName("MqttAddTabButton")
        self.add_tab_btn.setFixedSize(28, 28)
        apply_themed_style(self.add_tab_btn, "tab_add_button")
        self.add_tab_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_tab_btn.setToolTip("打开功能页签")
        self.add_tab_btn.clicked.connect(self._on_add_tab_clicked)
        self.tab_layout.addWidget(self.add_tab_btn)

        top_layout.addWidget(self.tab_container, 1)
        layout.addWidget(self.top_container)

        self.content_stack = QStackedWidget(self)
        self.content_stack.setObjectName("TestMgmtToolsStack")
        layout.addWidget(self.content_stack, 1)

        self.tab_container.installEventFilter(self)
        self.apply_theme()

    # --- public API ---------------------------------------------------------

    def set_project_path(self, path: str | None) -> None:
        self._project_path = str(path or "").strip() or None
        if self._file_browser is not None:
            self._file_browser.set_root(self._project_path)

    def preferred_width(self) -> int:
        return self._TOOLS_WIDTH

    def apply_theme(self) -> None:
        try:
            self.top_container.setStyleSheet(
                global_style_manager.get_style("tab", "top_container")
            )
        except Exception:
            pass
        apply_themed_style(self.add_tab_btn, "tab_add_button")
        if self.tabs:
            self.update_tab_style()
        for w in self._content_widgets:
            apply = getattr(w, "apply_theme", None)
            if callable(apply):
                apply()

    # --- TabUIManager host hooks --------------------------------------------

    def update_tab_style(self, previous_index=None) -> None:
        if not self.tabs or not self.tab_labels:
            return
        self.tab_ui_manager.update_tab_style(
            self.tabs,
            self.tab_labels,
            self.active_tab_index,
            previous_index,
            self.close_buttons,
            self.hovered_tab_index,
            self.tab_separators,
        )

    def save_tab_state(self) -> None:
        """非 MQTT 页签：不落盘。"""
        return None

    def sync_tab_slide_chrome(self, *, animated: bool = False) -> None:
        _ = animated
        return None

    def update_tab_widths(self) -> None:
        if not self.tabs:
            return
        width = self.width() or (self.parent.width() if self.parent else 400)
        self.tab_ui_manager.update_tab_widths(
            self.tabs,
            max(280, int(width)),
            self.active_tab_index,
            tab_labels=self.tab_labels,
            is_mqtt=False,
        )

    def on_close_tab_clicked(self, tab_index: int) -> None:
        self._close_tab(int(tab_index))

    def eventFilter(self, obj, event):  # noqa: N802
        if obj in self.tabs:
            try:
                idx = self.tabs.index(obj)
            except ValueError:
                return super().eventFilter(obj, event)
            et = event.type()
            if et == QEvent.Type.Enter:
                self.hovered_tab_index = idx
                self.update_tab_style()
            elif et == QEvent.Type.Leave:
                self.hovered_tab_index = -1
                self.update_tab_style()
            elif et == QEvent.Type.MouseButtonPress:
                if event.button() == Qt.MouseButton.LeftButton:
                    self._activate_tab(idx)
                    return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.update_tab_widths()

    # --- add / close / activate ---------------------------------------------

    def _on_add_tab_clicked(self) -> None:
        menu = QMenu(self)
        install_fusion_menu_style(menu)
        menu.setStyleSheet(self._menu_stylesheet())
        file_act = menu.addAction("文件")
        browser_act = menu.addAction("浏览器")
        plan_act = menu.addAction("计划")
        terminal_act = menu.addAction("终端")
        chosen = menu.exec(
            self.add_tab_btn.mapToGlobal(self.add_tab_btn.rect().bottomLeft())
        )
        if chosen == file_act:
            self.open_file_tab()
        elif chosen == browser_act:
            self.open_browser_tab()
        elif chosen == plan_act:
            self.open_plan_tab()
        elif chosen == terminal_act:
            self.open_terminal_tab()

    def open_file_tab(self) -> None:
        for i, kind in enumerate(self._kinds):
            if kind == self._KIND_FILE:
                self._activate_tab(i)
                return
        self._add_tab("文件", self._KIND_FILE)

    def preview_file(self, path: str) -> None:
        """展开文件页签并以附件模式预览（隐藏右树）。"""
        target = str(path or "").strip()
        if not target:
            return
        self.open_file_tab()
        if self._file_browser is not None:
            self._file_browser.open_path(target, hide_tree=True)

    def _browser_tab_count(self) -> int:
        return sum(1 for kind in self._kinds if kind == self._KIND_BROWSER)

    def _reuse_browser_tab(self, *, prefer_active: bool = True) -> int | None:
        """激活并返回已有浏览器 content index；无则 None。优先活跃，否则最旧。"""
        browser_indices = [
            i for i, kind in enumerate(self._kinds) if kind == self._KIND_BROWSER
        ]
        if not browser_indices:
            return None
        active = int(self.active_tab_index or 0)
        if prefer_active and active in browser_indices:
            self._activate_tab(active)
            return active
        oldest = browser_indices[0]
        self._activate_tab(oldest)
        return oldest

    def open_browser_tab(
        self,
        *,
        start_url: str | None = None,
        show_home: bool = True,
    ) -> dict:
        """打开浏览器页签；达上限时复用最旧/活跃页签，不新建 Chromium。

        返回 ``{created, reused, tab, tab_title, message}``。
        ``start_url`` 为 http(s) 时首屏直接打开目标，避免欢迎页再跳转。
        Agent 路径请传 ``show_home=False``，减少整窗闪动。
        """
        if self._browser_tab_count() >= MAX_BROWSER_TABS:
            content_i = self._reuse_browser_tab(prefer_active=True)
            if content_i is None:
                return {
                    "created": False,
                    "reused": False,
                    "tab": None,
                    "tab_title": "",
                    "message": f"浏览器页签已达上限（{MAX_BROWSER_TABS}），且无法复用",
                }
            b_idx = sum(
                1
                for i in range(content_i)
                if i < len(self._kinds) and self._kinds[i] == self._KIND_BROWSER
            )
            title = self._browser_tab_title(content_i)
            return {
                "created": False,
                "reused": True,
                "tab": b_idx,
                "tab_title": title,
                "message": (
                    f"浏览器页签已达上限（{MAX_BROWSER_TABS}），"
                    f"已复用「{title or f'#{b_idx}'}」；请优先复用现有页签"
                ),
            }
        self._browser_seq += 1
        title = "浏览器" if self._browser_seq == 1 else f"浏览器 {self._browser_seq}"
        # 标题冲突时递增
        while self.tab_ui_manager.is_tab_title_exists(self.tab_pages, title):
            self._browser_seq += 1
            title = f"浏览器 {self._browser_seq}"
        before = len(self._kinds)
        self._add_tab(
            title,
            self._KIND_BROWSER,
            browser_start_url=start_url,
            browser_show_home=show_home,
        )
        created = len(self._kinds) > before
        browsers = self.list_browser_tabs()
        b_idx = len(browsers) - 1 if browsers else 0
        return {
            "created": created,
            "reused": False,
            "tab": b_idx if created else None,
            "tab_title": title if created else "",
            "message": "" if created else "无法打开浏览器页签",
        }

    def warm_webengine(self) -> None:
        """后台预热 Chromium（不展开功能区、不建可见页签）。"""
        from components.test_mgmt.test_mgmt_web_browser import warm_webengine_process

        warm_webengine_process(self)

    def _as_browser_widget(self, widget) -> TestMgmtWebBrowser | None:
        if isinstance(widget, TestMgmtWebBrowser):
            return widget
        # Duck-type for tests / stubs (kind already filtered as browser).
        if widget is not None and callable(getattr(widget, "is_available", None)):
            return widget  # type: ignore[return-value]
        return None

    def _browser_tab_title(self, content_index: int) -> str:
        if 0 <= content_index < len(self.tab_pages):
            page = self.tab_pages[content_index]
            if isinstance(page, dict):
                return str(page.get("title") or "").strip()
        if 0 <= content_index < len(self.tab_labels):
            label = self.tab_labels[content_index]
            try:
                full = label.property("fullText")
                if full:
                    return str(full).strip()
                return str(label.text() or "").strip()
            except Exception:
                pass
        return ""

    def list_browser_tabs(self) -> list[dict]:
        """0-based browser-only index + title (+ whether active)."""
        out: list[dict] = []
        browser_i = 0
        for i, kind in enumerate(self._kinds):
            if kind != self._KIND_BROWSER:
                continue
            title = self._browser_tab_title(i)
            widget = self._content_widgets[i] if i < len(self._content_widgets) else None
            url = ""
            browser = self._as_browser_widget(widget)
            if browser is not None:
                try:
                    url = browser.current_url()
                except Exception:
                    url = ""
            out.append(
                {
                    "index": browser_i,
                    "title": title,
                    "active": i == int(self.active_tab_index or 0),
                    "url": url,
                }
            )
            browser_i += 1
        return out

    def ensure_browser_tab(self, tab=None) -> TestMgmtWebBrowser | None:
        """Resolve browser by optional ``tab`` (index / title / ``\"new\"``).

        Default (omit ``tab``): active browser tab if current; else first existing
        browser tab; else create one.
        """
        meta = self._resolve_browser_tab(tab)
        return meta.get("browser")

    def _resolve_browser_tab(self, tab=None) -> dict:
        """Return ``{browser, tab, tab_title, error}``."""
        raw = tab

        def _meta(
            browser: TestMgmtWebBrowser | None,
            *,
            index: int | None = None,
            title: str = "",
            error: str = "",
        ) -> dict:
            return {
                "browser": browser,
                "tab": index,
                "tab_title": title,
                "error": error,
            }

        # Collect browser content indices
        browser_indices: list[int] = [
            i for i, kind in enumerate(self._kinds) if kind == self._KIND_BROWSER
        ]

        def _at(browser_index: int) -> dict:
            if browser_index < 0 or browser_index >= len(browser_indices):
                return _meta(
                    None,
                    error=f"浏览器页签索引越界：{browser_index}（共 {len(browser_indices)} 个）",
                )
            content_i = browser_indices[browser_index]
            widget = (
                self._content_widgets[content_i]
                if content_i < len(self._content_widgets)
                else None
            )
            browser = self._as_browser_widget(widget)
            if browser is None:
                return _meta(None, error="页签内容不是浏览器")
            self._activate_tab(content_i)
            return _meta(
                browser,
                index=browser_index,
                title=self._browser_tab_title(content_i),
            )

        # Explicit: open a fresh browser tab（达上限则复用，不新建 Chromium）
        if isinstance(raw, str) and raw.strip().lower() == "new":
            info = self.open_browser_tab(show_home=False)
            # refresh indices after open/reuse
            browser_indices = [
                i for i, kind in enumerate(self._kinds) if kind == self._KIND_BROWSER
            ]
            b_idx = info.get("tab")
            if isinstance(b_idx, int) and 0 <= b_idx < len(browser_indices):
                out = _at(b_idx)
                msg = str(info.get("message") or "")
                if msg:
                    out["message"] = msg
                if info.get("reused"):
                    out["reused"] = True
                return out
            return _meta(
                None,
                error=str(info.get("message") or "无法打开新浏览器页签"),
            )

        # int / numeric string → 0-based among browser tabs
        if isinstance(raw, bool):
            pass  # fall through — bool is subclass of int; treat as invalid/default
        elif isinstance(raw, int):
            return _at(int(raw))
        elif isinstance(raw, float) and raw == int(raw):
            return _at(int(raw))
        elif isinstance(raw, str) and raw.strip() != "":
            text = raw.strip()
            if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
                return _at(int(text))
            # title: exact then contains
            exact: list[int] = []
            contains: list[int] = []
            for bi, content_i in enumerate(browser_indices):
                title = self._browser_tab_title(content_i)
                if title == text:
                    exact.append(bi)
                elif text.lower() in title.lower():
                    contains.append(bi)
            pick = exact[0] if exact else (contains[0] if contains else None)
            if pick is None:
                return _meta(None, error=f"未找到标题匹配的浏览器页签：{text}")
            return _at(pick)

        # Default: active browser, else first, else create
        active = int(self.active_tab_index or 0)
        if 0 <= active < len(self._kinds) and self._kinds[active] == self._KIND_BROWSER:
            widget = (
                self._content_widgets[active]
                if active < len(self._content_widgets)
                else None
            )
            browser = self._as_browser_widget(widget)
            if browser is not None:
                # browser-only index
                b_idx = sum(
                    1
                    for i in range(active)
                    if i < len(self._kinds) and self._kinds[i] == self._KIND_BROWSER
                )
                return _meta(
                    browser,
                    index=b_idx,
                    title=self._browser_tab_title(active),
                )

        if browser_indices:
            return _at(0)

        # Agent/ensure 默认不渲染欢迎页，避免随后 navigate 二次加载像「程序重载」
        info = self.open_browser_tab(show_home=False)
        browser_indices = [
            i for i, kind in enumerate(self._kinds) if kind == self._KIND_BROWSER
        ]
        b_idx = info.get("tab")
        if isinstance(b_idx, int) and 0 <= b_idx < len(browser_indices):
            return _at(b_idx)
        return _meta(
            None,
            error=str(info.get("message") or "无法打开浏览器页签"),
        )

    def active_browser(self) -> TestMgmtWebBrowser | None:
        return self.ensure_browser_tab()

    def run_browser_action(self, action: str, arguments: dict | None = None) -> dict:
        """Agent / Workspace 统一入口：在指定/活跃浏览器页签执行动作。"""
        args = arguments if isinstance(arguments, dict) else {}
        name = str(action or "").strip()
        tab_arg = args.get("tab") if "tab" in args else None

        def _with_tab(result: dict, *, tab_meta: dict, reuse_msg: str = "") -> dict:
            out = dict(result)
            if reuse_msg:
                out.setdefault("message", reuse_msg)
            if tab_meta.get("tab") is not None:
                out.setdefault("tab", tab_meta["tab"])
            if tab_meta.get("tab_title"):
                out.setdefault("tab_title", tab_meta["tab_title"])
            return out

        # 首次 navigate：先于 resolve 建页并直达 URL，避免 blank 页再二次 load
        if name == "browser_navigate":
            url = str(args.get("url") or args.get("href") or "").strip()
            timeout_ms = int(args.get("timeout_ms") or 30_000)
            wait_until = str(args.get("wait_until") or "load").strip() or "load"
            browser_indices = [
                i for i, kind in enumerate(self._kinds) if kind == self._KIND_BROWSER
            ]
            if (
                not browser_indices
                and (tab_arg is None or tab_arg == "")
                and url
            ):
                info = self.open_browser_tab(start_url=url, show_home=False)
                resolved = self._resolve_browser_tab(info.get("tab"))
                browser = resolved.get("browser")
                tab_meta = {
                    "tab": resolved.get("tab"),
                    "tab_title": resolved.get("tab_title") or "",
                }
                if browser is None or not browser.is_available():
                    return {
                        "ok": False,
                        "tool": "browser_navigate",
                        "error": resolved.get("error")
                        or info.get("message")
                        or "无法打开浏览器页签",
                        **tab_meta,
                    }
                until = (
                    wait_until
                    if wait_until in {"load", "domcontentloaded", "networkidle"}
                    else "load"
                )
                if until == "domcontentloaded":
                    loaded = browser._wait_ready_state(timeout_ms=timeout_ms)
                else:
                    loaded = browser.wait_loaded(timeout_ms=timeout_ms)
                    if loaded and until == "networkidle":
                        browser._settle_ms(300)
                ok = bool(loaded and getattr(browser, "_load_ok", None) is not False)
                return _with_tab(
                    {
                        "ok": ok,
                        "tool": "browser_navigate",
                        "url": browser.current_url() or url,
                        "wait_until": until,
                        "tabs": self.list_browser_tabs(),
                        "text": f"已打开 {browser.current_url() or url}" if ok else "",
                        "error": "" if ok else f"加载超时（>{int(timeout_ms)}ms）",
                    },
                    tab_meta=tab_meta,
                    reuse_msg=str(info.get("message") or ""),
                )

        resolved = self._resolve_browser_tab(tab_arg)
        browser = resolved.get("browser")
        tab_meta = {
            "tab": resolved.get("tab"),
            "tab_title": resolved.get("tab_title") or "",
        }
        reuse_msg = str(resolved.get("message") or "").strip()
        if browser is None:
            return {
                "ok": False,
                "tool": name or "browser",
                "error": resolved.get("error") or "无法打开浏览器页签",
                **tab_meta,
            }
        if not browser.is_available():
            return {
                "ok": False,
                "tool": name or "browser",
                "error": "浏览器引擎不可用（需 PyQt6-WebEngine）",
                **tab_meta,
            }

        def _finish(result: dict) -> dict:
            return _with_tab(result, tab_meta=tab_meta, reuse_msg=reuse_msg)

        frame_sel = str(args.get("frame_selector") or args.get("frame") or "").strip()

        if name == "browser_navigate":
            url = str(args.get("url") or args.get("href") or "").strip()
            timeout_ms = int(args.get("timeout_ms") or 30_000)
            wait_until = str(args.get("wait_until") or "load").strip() or "load"
            result = browser.navigate(
                url, wait=True, timeout_ms=timeout_ms, wait_until=wait_until
            )
            tabs = self.list_browser_tabs()
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_navigate",
                    "url": result.get("url") or url,
                    "wait_until": result.get("wait_until") or wait_until,
                    "tabs": tabs,
                    "text": f"已打开 {result.get('url') or url}"
                    if result.get("ok")
                    else "",
                    "error": result.get("error") or "",
                }
            )
        if name == "browser_snapshot":
            mode = str(args.get("mode") or "text").strip().lower() or "text"
            if mode == "elements":
                max_el = int(args.get("max_elements") or args.get("limit") or 80)
                result = browser.snapshot_elements(
                    max_elements=max_el, frame_selector=frame_sel
                )
                url = str(result.get("url") or browser.current_url())
                return _finish(
                    {
                        "ok": bool(result.get("ok")),
                        "tool": "browser_snapshot",
                        "mode": "elements",
                        "url": url,
                        "elements": result.get("elements") or [],
                        "text": str(result.get("text") or ""),
                        "error": result.get("error") or "",
                        "frame_selector": frame_sel,
                    }
                )
            max_chars = int(args.get("max_chars") or args.get("limit") or 8_000)
            result = browser.snapshot_text(
                max_chars=max_chars, frame_selector=frame_sel
            )
            text = str(result.get("text") or "")
            url = str(result.get("url") or browser.current_url())
            body = f"URL: {url}\n\n{text}".strip()
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_snapshot",
                    "mode": "text",
                    "url": url,
                    "text": body,
                    "error": result.get("error") or "",
                    "frame_selector": frame_sel,
                }
            )
        if name == "browser_screenshot":
            root = str(self._project_path or "").strip()
            if not root:
                return _finish(
                    {
                        "ok": False,
                        "tool": "browser_screenshot",
                        "error": "未设置项目路径，无法保存截图",
                    }
                )
            out_dir = Path(root) / "output" / "browser"
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                return _finish(
                    {
                        "ok": False,
                        "tool": "browser_screenshot",
                        "error": f"无法创建截图目录：{exc}",
                    }
                )
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = str(out_dir / f"screenshot_{stamp}.png")
            result = browser.screenshot(path)
            if result.get("ok"):
                try:
                    rotate_output_artifacts(
                        out_dir, pattern="screenshot_*.png", keep=BROWSER_ARTIFACT_KEEP
                    )
                except Exception:
                    pass
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_screenshot",
                    "path": str(result.get("path") or path) if result.get("ok") else "",
                    "url": result.get("url") or browser.current_url(),
                    "text": f"截图已保存：`{result.get('path') or path}`"
                    if result.get("ok")
                    else "",
                    "error": result.get("error") or "",
                }
            )
        if name == "browser_click":
            selector = str(args.get("selector") or args.get("css") or "").strip()
            ref = str(args.get("ref") or "").strip()
            result = browser.click_selector(
                selector, ref=ref, frame_selector=frame_sel
            )
            target = ref or selector
            payload: dict[str, Any] = {
                "ok": bool(result.get("ok")),
                "tool": "browser_click",
                "selector": result.get("selector") or selector,
                "ref": ref,
                "frame_selector": frame_sel,
                "text": f"已点击 `{target}`" if result.get("ok") else "",
                "error": result.get("error") or "",
                "url": browser.current_url(),
            }
            for key in (
                "hit_ok",
                "hitTarget",
                "overlays",
                "url_changed",
                "activeElement",
            ):
                if key in result:
                    payload[key] = result[key]
            return _finish(payload)
        if name == "browser_type":
            selector = str(args.get("selector") or args.get("css") or "").strip()
            ref = str(args.get("ref") or "").strip()
            text = str(args.get("text") or args.get("value") or "")
            clear = bool(args.get("clear", True))
            result = browser.type_selector(
                selector, text, clear=clear, ref=ref, frame_selector=frame_sel
            )
            target = ref or selector
            ok = bool(result.get("ok"))
            after = str(result.get("value_after") or "")
            if ok:
                agent_text = f"已向 `{target}` 输入（校验值={after!r}）"
            else:
                agent_text = ""
            payload = {
                "ok": ok,
                "tool": "browser_type",
                "selector": result.get("selector") or selector,
                "ref": ref,
                "frame_selector": frame_sel,
                "text": agent_text,
                "error": result.get("error") or "",
                "url": browser.current_url(),
                "value_after": after,
                "value_matches": result.get("value_matches"),
                "wanted": text,
            }
            for key in ("hit_ok", "probe", "hitTarget", "overlays", "method"):
                if key in result:
                    payload[key] = result[key]
            return _finish(payload)
        if name == "browser_fill":
            selector = str(args.get("selector") or args.get("css") or "").strip()
            ref = str(args.get("ref") or "").strip()
            text = str(args.get("text") or args.get("value") or "")
            clear = bool(args.get("clear", True))
            result = browser.fill_selector(
                selector, text, clear=clear, ref=ref, frame_selector=frame_sel
            )
            target = ref or selector
            ok = bool(result.get("ok"))
            after = str(result.get("value_after") or "")
            agent_text = (
                f"已向 `{target}` 填充（校验值={after!r}）" if ok else ""
            )
            return _finish(
                {
                    "ok": ok,
                    "tool": "browser_fill",
                    "selector": result.get("selector") or selector,
                    "ref": ref,
                    "frame_selector": frame_sel,
                    "text": agent_text,
                    "error": result.get("error") or "",
                    "url": browser.current_url(),
                    "value_after": after,
                    "value_matches": result.get("value_matches"),
                    "wanted": text,
                }
            )
        if name == "browser_scroll":
            selector = str(args.get("selector") or args.get("css") or "").strip()
            ref = str(args.get("ref") or "").strip()
            delta_y = int(args.get("delta_y") or args.get("delta") or 0)
            to = str(args.get("to") or "").strip().lower()
            result = browser.scroll_target(
                selector,
                ref=ref,
                delta_y=delta_y,
                to=to,
                frame_selector=frame_sel,
            )
            target = ref or selector or "window"
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_scroll",
                    "selector": result.get("selector") or selector,
                    "ref": ref,
                    "frame_selector": frame_sel,
                    "delta_y": result.get("delta_y", delta_y),
                    "to": result.get("to") or to,
                    "scope": result.get("scope") or "",
                    "text": f"已滚动 `{target}`" if result.get("ok") else "",
                    "error": result.get("error") or "",
                    "url": browser.current_url(),
                }
            )
        if name == "browser_press_key":
            key = str(args.get("key") or "").strip()
            modifiers = args.get("modifiers")
            selector = str(args.get("selector") or args.get("css") or "").strip()
            ref = str(args.get("ref") or "").strip()
            result = browser.press_key_target(
                key,
                modifiers=modifiers,
                css=selector,
                ref=ref,
                frame_selector=frame_sel,
            )
            target = ref or selector or "focus"
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_press_key",
                    "key": result.get("key") or key,
                    "selector": result.get("selector") or selector,
                    "ref": ref,
                    "frame_selector": frame_sel,
                    "method": result.get("method") or "",
                    "text": f"已按键 `{result.get('key') or key}` @ `{target}`"
                    if result.get("ok")
                    else "",
                    "error": result.get("error") or "",
                    "url": browser.current_url(),
                }
            )
        if name == "browser_select_option":
            selector = str(args.get("selector") or args.get("css") or "").strip()
            ref = str(args.get("ref") or "").strip()
            value = str(args.get("value") or "").strip()
            label = str(args.get("label") or args.get("text") or "").strip()
            index_arg = args.get("index")
            index: int | None
            if index_arg is not None and str(index_arg).strip() != "":
                try:
                    index = int(index_arg)
                except (TypeError, ValueError):
                    index = None
            else:
                index = None
            result = browser.select_option_target(
                selector,
                ref=ref,
                value=value,
                label=label,
                index=index,
                frame_selector=frame_sel,
            )
            target = ref or selector
            picked = result.get("label") or result.get("value") or label or value
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_select_option",
                    "selector": result.get("selector") or selector,
                    "ref": ref,
                    "frame_selector": frame_sel,
                    "value": result.get("value") or value,
                    "label": result.get("label") or label,
                    "index": result.get("index"),
                    "text": f"已选择 `{target}` → {picked!r}"
                    if result.get("ok")
                    else "",
                    "error": result.get("error") or "",
                    "url": browser.current_url(),
                }
            )
        if name == "browser_hover":
            selector = str(args.get("selector") or args.get("css") or "").strip()
            ref = str(args.get("ref") or "").strip()
            result = browser.hover_target(
                selector, ref=ref, frame_selector=frame_sel
            )
            target = ref or selector
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_hover",
                    "selector": result.get("selector") or selector,
                    "ref": ref,
                    "frame_selector": frame_sel,
                    "hit_matches": result.get("hitMatches"),
                    "text": f"已悬停 `{target}`" if result.get("ok") else "",
                    "error": result.get("error") or "",
                    "url": browser.current_url(),
                }
            )
        if name == "browser_navigate_history":
            action = str(args.get("action") or "back").strip().lower() or "back"
            timeout_ms = int(args.get("timeout_ms") or args.get("timeout") or 30_000)
            result = browser.navigate_history(
                action, wait=True, timeout_ms=timeout_ms
            )
            labels = {"back": "后退", "forward": "前进", "reload": "刷新"}
            label = labels.get(action, action)
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_navigate_history",
                    "action": result.get("action") or action,
                    "url": result.get("url") or browser.current_url(),
                    "text": f"已{label} → {result.get('url') or browser.current_url()}"
                    if result.get("ok")
                    else "",
                    "error": result.get("error") or "",
                }
            )
        if name == "browser_wait":
            selector = str(args.get("selector") or args.get("css") or "").strip()
            ref = str(args.get("ref") or "").strip()
            state = str(args.get("state") or "visible").strip() or "visible"
            wait_text = str(args.get("text") or "").strip()
            timeout_ms = int(args.get("timeout_ms") or args.get("timeout") or 10_000)
            result = browser.wait_selector(
                selector,
                ref=ref,
                state=state,
                text=wait_text,
                timeout_ms=timeout_ms,
                frame_selector=frame_sel,
            )
            target = ref or selector or wait_text
            ok_msg = {
                "visible": f"已等到 `{target}`",
                "hidden": f"已确认隐藏 `{target}`",
                "text": f"已等到文本 «{wait_text}»",
            }.get(state, f"已等到 `{target}`")
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_wait",
                    "selector": result.get("selector") or selector,
                    "ref": ref,
                    "state": result.get("state") or state,
                    "frame_selector": frame_sel,
                    "text": ok_msg if result.get("ok") else "",
                    "error": result.get("error") or "",
                    "url": result.get("url") or browser.current_url(),
                }
            )
        if name == "browser_cookies_export":
            root = str(self._project_path or "").strip()
            if not root:
                return _finish(
                    {
                        "ok": False,
                        "tool": "browser_cookies_export",
                        "error": "未设置项目路径，无法导出 Cookie",
                    }
                )
            out_dir = Path(root) / "output" / "browser"
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                return _finish(
                    {
                        "ok": False,
                        "tool": "browser_cookies_export",
                        "error": f"无法创建目录：{exc}",
                    }
                )
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = str(out_dir / f"cookies_{stamp}.json")
            domain = str(args.get("domain") or args.get("domain_filter") or "").strip()
            result = browser.export_cookies(path, domain_filter=domain)
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_cookies_export",
                    "path": str(result.get("path") or "") if result.get("ok") else "",
                    "count": result.get("count") or 0,
                    "url": result.get("url") or browser.current_url(),
                    "text": str(result.get("text") or ""),
                    "error": result.get("error") or "",
                }
            )
        if name == "browser_cookies_import":
            path = str(
                args.get("path") or args.get("file") or args.get("source") or ""
            ).strip()
            cookies_arg = args.get("cookies")
            reload = bool(args.get("reload", True))
            source: object = path
            if not path and cookies_arg is not None:
                source = {"cookies": cookies_arg} if isinstance(cookies_arg, list) else cookies_arg
            if not path and cookies_arg is None:
                return _finish(
                    {
                        "ok": False,
                        "tool": "browser_cookies_import",
                        "error": "缺少 path 或 cookies",
                    }
                )
            # Resolve relative path against project root
            if path and not Path(path).is_absolute():
                root = str(self._project_path or "").strip()
                if root:
                    source = str(Path(root) / path)
            result = browser.import_cookies(source, reload=reload)
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_cookies_import",
                    "count": result.get("count") or 0,
                    "url": result.get("url") or browser.current_url(),
                    "text": str(result.get("text") or ""),
                    "error": result.get("error") or "",
                }
            )
        if name == "browser_eval":
            expression = str(
                args.get("expression") or args.get("code") or args.get("js") or ""
            )
            timeout_ms = int(args.get("timeout_ms") or args.get("timeout") or 8_000)
            max_chars = int(args.get("max_chars") or 12_000)
            result = browser.eval_js(
                expression, timeout_ms=timeout_ms, max_chars=max_chars
            )
            return _finish(
                {
                    "ok": bool(result.get("ok")),
                    "tool": "browser_eval",
                    "value": result.get("value"),
                    "text": str(result.get("text") or ""),
                    "truncated": bool(result.get("truncated")),
                    "error": result.get("error") or "",
                    "url": browser.current_url(),
                }
            )
        return _finish(
            {"ok": False, "tool": name or "browser", "error": f"未知浏览器动作：{name}"}
        )

    def open_plan_tab(self) -> None:
        for i, kind in enumerate(self._kinds):
            if kind == self._KIND_PLAN:
                self._activate_tab(i)
                return
        self._add_tab("计划", self._KIND_PLAN)

    def open_terminal_tab(self) -> None:
        for i, kind in enumerate(self._kinds):
            if kind == self._KIND_TERMINAL:
                self._activate_tab(i)
                return
        self._add_tab("终端", self._KIND_TERMINAL)

    def append_terminal_output(
        self,
        command: str,
        stdout: str,
        stderr: str,
        exit_code: int,
    ) -> None:
        """打开终端页签并追加 shell 输出。"""
        self.open_terminal_tab()
        if self._terminal_panel is not None:
            self._terminal_panel.append_shell_output(
                command, stdout, stderr, exit_code
            )

    def begin_terminal_command(self, command: str) -> None:
        self.open_terminal_tab()
        if self._terminal_panel is not None:
            self._terminal_panel.begin_shell_command(command)

    def append_terminal_chunk(self, stdout: str = "", stderr: str = "") -> None:
        if self._terminal_panel is not None:
            self._terminal_panel.append_live_chunk(stdout, stderr)

    def plan_panel(self) -> TestMgmtPlanPanel | None:
        return self._plan_panel

    def set_plan(self, plan) -> None:
        self.open_plan_tab()
        if self._plan_panel is not None:
            self._plan_panel.set_plan(plan)

    def _add_tab(
        self,
        title: str,
        kind: str,
        *,
        browser_start_url: str | None = None,
        browser_show_home: bool = True,
    ) -> None:
        ok = self.tab_ui_manager.add_new_tab(title, self, is_mqtt=False)
        if not ok:
            return
        if kind == self._KIND_FILE:
            widget = TestMgmtFileBrowser(self)
            widget.set_root(self._project_path)
            self._file_browser = widget
        elif kind == self._KIND_PLAN:
            widget = TestMgmtPlanPanel(self)
            self._plan_panel = widget
        elif kind == self._KIND_TERMINAL:
            widget = TestMgmtTerminalPanel(self)
            widget.stop_requested.connect(self.terminal_stop_requested.emit)
            self._terminal_panel = widget
        else:
            start = str(browser_start_url or "").strip() or "about:blank"
            widget = TestMgmtWebBrowser(
                self,
                start_url=start,
                show_home=bool(browser_show_home),
            )
        self._content_widgets.append(widget)
        self._kinds.append(kind)
        self.content_stack.addWidget(widget)
        self._activate_tab(len(self.tabs) - 1)
        self.tab_ui_manager.update_add_tab_button_visibility(self.tabs, self.add_tab_btn)
        self.update_tab_widths()

    def _activate_tab(self, index: int) -> None:
        if index < 0 or index >= len(self.tabs):
            return
        prev = self.active_tab_index
        self.active_tab_index = index
        self.content_stack.setCurrentIndex(index)
        self.update_tab_style(previous_index=prev)
        self.update_tab_widths()

    def _close_tab(self, index: int) -> None:
        if index < 0 or index >= len(self.tabs):
            return
        tab = self.tabs.pop(index)
        label = self.tab_labels.pop(index) if index < len(self.tab_labels) else None
        close_btn = (
            self.close_buttons.pop(index) if index < len(self.close_buttons) else None
        )
        sep = (
            self.tab_separators.pop(index) if index < len(self.tab_separators) else None
        )
        if index < len(self.tab_pages):
            self.tab_pages.pop(index)
        kind = self._kinds.pop(index) if index < len(self._kinds) else ""
        widget = (
            self._content_widgets.pop(index)
            if index < len(self._content_widgets)
            else None
        )

        self.tab_layout.removeWidget(tab)
        tab.deleteLater()
        if label is not None:
            pass
        if close_btn is not None:
            pass
        if sep is not None:
            self.tab_layout.removeWidget(sep)
            sep.deleteLater()
        if widget is not None:
            self.content_stack.removeWidget(widget)
            if kind == self._KIND_FILE and widget is self._file_browser:
                self._file_browser = None
            if kind == self._KIND_PLAN and widget is self._plan_panel:
                self._plan_panel = None
            if kind == self._KIND_TERMINAL and widget is self._terminal_panel:
                self._terminal_panel = None
            shutdown = getattr(widget, "shutdown", None)
            if callable(shutdown):
                try:
                    shutdown()
                except Exception:
                    pass
            widget.deleteLater()

        if not self.tabs:
            self.active_tab_index = 0
            self.hovered_tab_index = -1
        else:
            new_idx = min(index, len(self.tabs) - 1)
            if self.active_tab_index >= len(self.tabs):
                self.active_tab_index = new_idx
            elif self.active_tab_index > index:
                self.active_tab_index -= 1
            self._activate_tab(self.active_tab_index)

        self.tab_ui_manager.update_add_tab_button_visibility(self.tabs, self.add_tab_btn)
        self.tab_ui_manager.update_tab_separators(self.tab_separators)
        self.update_tab_widths()
        self.tab_ui_manager.invalidate_tab_width_cache()

    def _menu_stylesheet(self) -> str:
        r = floating_menu_radius_px()
        r_item = token_radius("sm")
        return f"""
            QMenu {{
                background-color: {floating_menu_fill_css()};
                border: 1px solid {floating_menu_border_css()};
                border-radius: {r}px;
                padding: 6px;
                font-size: 10pt;
            }}
            QMenu::item {{
                padding: 8px 18px 8px 14px;
                color: {floating_menu_text_css()};
                border-radius: {r_item}px;
            }}
            QMenu::item:selected {{
                background-color: {floating_menu_item_hover_css()};
            }}
        """
