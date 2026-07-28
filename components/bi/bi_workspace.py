"""BI workspace: left preview cards + right BiWorkspaceShell (content_stack page)."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from components.alm.http.alm_ui_constants import LEFT_PANEL_WIDTH
from components.bi.bi_left_panel import BiLeftPanel, apply_bi_left_panel_theme
from utils.style_manager import global_style_manager
from utils.theme_palette import main_splitter_stylesheet


class BiWorkspace(QWidget):
    """Full BI dashboard hosted in MainWindow.content_stack."""

    def __init__(self, main_window, parent=None, left_width: int = LEFT_PANEL_WIDTH):
        parent_widget = parent
        if parent_widget is None and isinstance(main_window, QWidget):
            parent_widget = main_window
        super().__init__(parent_widget)
        self._main_window = main_window
        self.sidebar = getattr(main_window, "sidebar", None)
        self._left_width = left_width
        self._bi_activated_once = False
        self._bi_workspace_shell = None
        self._bi_workspace_page = None
        self._bi_left_panel: BiLeftPanel | None = None
        self._notify_debounce = QTimer(self)
        self._notify_debounce.setSingleShot(True)
        self._notify_debounce.setInterval(400)
        self._notify_debounce.timeout.connect(self._flush_notify_data_changed)
        self._pending_notify_reason = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStyleSheet(main_splitter_stylesheet())
        root.addWidget(self.splitter)

        self._bi_left_panel = BiLeftPanel(self, title="BI", default_index=0)
        self._bi_left_panel.setFixedWidth(left_width)
        self.splitter.addWidget(self._bi_left_panel)

        from components.bi.bi_workspace_shell import BiWorkspaceShell

        shell = BiWorkspaceShell(self, main_window=self)
        self._bi_workspace_shell = shell
        self._bi_workspace_page = shell.email_page
        self.splitter.addWidget(shell)
        self.splitter.setSizes([left_width, max(600, left_width * 2)])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)

        from utils.splitter_hover_filter import SplitterHandleHoverFilter

        self._hover_filter = SplitterHandleHoverFilter(self.splitter, vertical=False)

        self._bi_left_panel.preview_item_selected.connect(self._on_preview_item_selected)
        shell.wire_left_panel(self._bi_left_panel)

    def _build_header(self, title: str | None = None, **_kwargs) -> QWidget:
        """BI 页顶栏：标题 + 右上角窗口控制（与 ALM 一致）。"""
        from components.common.app_page_chrome import build_app_page_header

        host_window = self._main_window if self._main_window is not None else self
        return build_app_page_header(
            self,
            title=title,
            main_window=host_window,
            include_window_controls=True,
        )

    def _refresh_app_page_header_window_controls(self, header: QWidget | None) -> None:
        from components.common.app_page_chrome import refresh_window_controls_in

        refresh_window_controls_in(header)

    # ------------------------------------------------------------------ host API (ST mixin parity)

    def notify_data_changed(self, reason: str = "", *, refresh_ui: bool = True) -> None:
        shell = self._bi_workspace_shell
        if shell is None or not hasattr(shell, "invalidate_data"):
            return
        shell.invalidate_data(reason)
        if not refresh_ui:
            return
        mw = self._main_window
        stack = getattr(mw, "content_stack", None) if mw is not None else None
        if stack is not None and stack.currentWidget() is not self:
            return
        # Coalesce rapid ALM sync notifies into one visible-page refresh.
        self._pending_notify_reason = reason or self._pending_notify_reason
        self._notify_debounce.start()

    def _flush_notify_data_changed(self) -> None:
        shell = self._bi_workspace_shell
        if shell is None:
            return
        mw = self._main_window
        stack = getattr(mw, "content_stack", None) if mw is not None else None
        if stack is not None and stack.currentWidget() is not self:
            return
        if hasattr(shell, "refresh_scope_options_if_needed"):
            shell.refresh_scope_options_if_needed(force=True)
        shell.refresh_visible_page(force=True)
        self._pending_notify_reason = ""

    def _notify_bi_data_changed(self, reason: str = "", *, refresh_ui: bool = True) -> None:
        self.notify_data_changed(reason, refresh_ui=refresh_ui)

    def _refresh_bi_project_selector(self, *, force: bool = False) -> None:
        shell = self._bi_workspace_shell
        if shell is None:
            return
        if hasattr(shell, "refresh_scope_options_if_needed"):
            shell.refresh_scope_options_if_needed(force=force)
        page = self._bi_workspace_page
        if page is not None and hasattr(page, "refresh_scope_options"):
            page.refresh_scope_options(force=force)

    def _apply_bi_page_on_switch(self) -> None:
        shell = self._bi_workspace_shell
        if shell is None:
            return
        if hasattr(shell, "refresh_scope_options_if_needed"):
            shell.refresh_scope_options_if_needed(force=False)
        if hasattr(shell, "refresh_visible_page"):
            shell.refresh_visible_page(force=True)

    def bi_selected_project(self):
        shell = self._bi_workspace_shell
        if shell is None:
            return None
        controller = getattr(shell, "filter_controller", None)
        if controller is None:
            return None
        return getattr(controller, "selected_project", None) or getattr(
            controller, "project_uuid", None
        )

    def bi_selected_scope(self):
        shell = self._bi_workspace_shell
        if shell is None:
            return None
        return getattr(shell, "filter_controller", None)

    def _alm_host(self):
        mw = self._main_window
        return getattr(mw, "alm_workspace", None) if mw is not None else None

    def _start_alm_member_search(self, *args, **kwargs):
        alm = self._alm_host()
        if alm is not None and hasattr(alm, "_start_alm_member_search"):
            return alm._start_alm_member_search(*args, **kwargs)
        return None

    @property
    def _alm_filter_panel(self):
        alm = self._alm_host()
        return getattr(alm, "_alm_filter_panel", None) if alm is not None else None

    def _on_preview_item_selected(self, index: int, _title: str = "") -> None:
        shell = self._bi_workspace_shell
        if shell is None:
            return
        shell.show_preview_index(index)
        QTimer.singleShot(0, self._apply_bi_page_on_switch)

    def on_shown(self) -> None:
        if not self._bi_activated_once:
            self._bi_activated_once = True
        mw = getattr(self, "_main_window", None)
        if mw is not None:
            try:
                from utils.theme_applier import catch_up_stale_theme

                catch_up_stale_theme(mw)
            except Exception:
                pass
        QTimer.singleShot(0, self._apply_bi_page_on_switch)

    def apply_theme(self) -> None:
        self.splitter.setStyleSheet(main_splitter_stylesheet())
        apply_bi_left_panel_theme(self._bi_left_panel)
        shell = self._bi_workspace_shell
        if shell is not None:
            if hasattr(shell, "apply_theme"):
                shell.apply_theme()
            else:
                shell.setStyleSheet(global_style_manager.get_style("window", "right_container"))
                for page in (
                    getattr(shell, "email_page", None),
                    getattr(shell, "headers_preview_page", None),
                    getattr(shell, "work_item_preview_page", None),
                    getattr(shell, "escape_rate_page", None),
                ):
                    if page is not None and hasattr(page, "apply_theme"):
                        page.apply_theme()

    def cleanup(self) -> None:
        try:
            self._notify_debounce.stop()
        except Exception:
            pass
        shell = self._bi_workspace_shell
        if shell is not None and hasattr(shell, "shutdown"):
            try:
                shell.shutdown()
            except Exception:
                pass
        self._bi_workspace_shell = None
        self._bi_workspace_page = None
        self._bi_left_panel = None
        self._main_window = None
        self.sidebar = None
