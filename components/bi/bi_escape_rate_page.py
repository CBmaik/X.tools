"""BI 线上 BUG 逃逸率子页。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QShowEvent
from PyQt6.QtWidgets import QFrame, QVBoxLayout, QWidget

from components.bi.bi_escape_rate_chart_panel import BiEscapeRateChartPanel
from components.bi.bi_metric_styles import bi_escape_filter_shell_stylesheet
from components.bi.bi_scope_filter import BiScopeFilterBar, BiScopeFilterController
from components.alm.http.alm_surface_styles import workspace_body_style
from components.common.app_page_chrome import (
    apply_workspace_page_chrome_theme,
    build_app_page_header,
)
from utils.style_manager import global_style_manager


class BiEscapeRatePage(QWidget):
    """线上 BUG 逃逸率：标题栏 + 筛选 + 柱状图 + 计算公式。"""

    summary_refresh_requested = pyqtSignal()

    _PAGE_TITLE = "线上BUG逃逸率"
    _SHELL_PAGE_INDEX = 3
    _FILTER_REFRESH_DEBOUNCE_MS = 100

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        main_window: QWidget | None = None,
        filter_controller: BiScopeFilterController | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiEscapeRatePage")
        self.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        self._main_window = main_window
        self._filter_controller = filter_controller or BiScopeFilterController(self)
        # 仅订阅 filters_changed：创建人/年季/分类变更均经 persist 单路径触发，避免双刷
        self._filter_controller.filters_changed.connect(self._on_filters_changed)

        self._filter_refresh_timer = QTimer(self)
        self._filter_refresh_timer.setSingleShot(True)
        self._filter_refresh_timer.setInterval(self._FILTER_REFRESH_DEBOUNCE_MS)
        self._filter_refresh_timer.timeout.connect(self._flush_filter_refresh)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_page_header(self._PAGE_TITLE))

        body = QWidget(self)
        body.setObjectName("AppWorkspaceBody")
        body.setStyleSheet(workspace_body_style())
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(8)

        from components.bi.bi_metric_styles import bi_escape_filter_shell_stylesheet

        self._filter_shell = QFrame(body)
        self._filter_shell.setObjectName("BiEscapeFilterShell")
        self._filter_shell.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        shell_layout = QVBoxLayout(self._filter_shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        self._filter_bar = BiScopeFilterBar(
            self._filter_shell,
            include_created_date=False,
            include_sprint_filter=False,
            include_creator_filter=False,
            include_escape_defect_filters=True,
            include_escape_created_period=True,
            layout_profile="escape",
        )
        self._filter_controller.register_bar(self._filter_bar)
        shell_layout.addWidget(self._filter_bar, 0)
        body_layout.addWidget(self._filter_shell, 0)

        self._chart_panel = BiEscapeRateChartPanel(
            body,
            filter_controller=self._filter_controller,
            source_bar=self._filter_bar,
        )
        self._chart_panel.chart_refreshed.connect(self.summary_refresh_requested.emit)
        body_layout.addWidget(self._chart_panel, 1)

        layout.addWidget(body, 1)
        self.apply_theme()

    @property
    def filter_controller(self) -> BiScopeFilterController:
        return self._filter_controller

    @property
    def filter_bar(self) -> BiScopeFilterBar:
        return self._filter_bar

    def activate_filters(self) -> None:
        """切到本页时锚定筛选条，避免读到邮件等其它页的 active bar。"""
        self._filter_controller.set_active_bar(self._filter_bar)

    def _build_page_header(self, title: str) -> QWidget:
        host = self._main_window
        if host is not None and hasattr(host, "_build_header"):
            return host._build_header(title)

        return build_app_page_header(
            self,
            title=title,
            main_window=self._main_window,
            include_window_controls=False,
        )

    def apply_theme(self) -> None:
        apply_workspace_page_chrome_theme(self)
        self._filter_shell.setStyleSheet(bi_escape_filter_shell_stylesheet())
        self._filter_bar.apply_theme()
        self._chart_panel.apply_theme()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self.activate_filters()
        years = self._filter_controller.selected_escape_years()
        if years:
            # 非 force：同筛选已落图则跳过，避免与 shell 二次刷新叠成「加载中…」风暴
            self.refresh_dashboard(force=False)
        self.summary_refresh_requested.emit()

    def _bi_shell(self):
        parent = self.parent()
        while parent is not None:
            if hasattr(parent, "mark_dirty") and hasattr(parent, "current_preview_index"):
                return parent
            parent = parent.parent()
        return None

    def _on_filters_changed(self, *_args) -> None:
        # 以本页可见为准：避免 shell index 误判导致只 mark_dirty 不刷图
        visible = self.isVisible()
        if not visible:
            shell = self._bi_shell()
            if shell is not None:
                shell.mark_dirty({int(self._SHELL_PAGE_INDEX)})
            return
        self.activate_filters()
        # 防抖合并连发，并以 force 按最新筛选重算
        self._filter_refresh_timer.start()

    def _flush_filter_refresh(self) -> None:
        if not self.isVisible():
            return
        self.refresh_dashboard(force=True)

    def ai_summary_context(self) -> dict:
        from components.bi.bi_ui_context import build_escape_rate_summary_context

        self.activate_filters()
        return build_escape_rate_summary_context(
            filter_controller=self._filter_controller,
            visible_keys=self._chart_panel.visible_metric_keys,
            series_list=self._chart_panel.latest_series,
            source_bar=self._filter_bar,
        )

    def refresh_dashboard(self, *, force: bool = False) -> None:
        self.activate_filters()
        self._chart_panel.refresh(force=force)

    def apply_metric_visibility(
        self,
        visible_keys: set[str],
        *,
        ordered_keys: list[str] | None = None,
    ) -> None:
        self._chart_panel.apply_metric_visibility(visible_keys, ordered_keys=ordered_keys)
        self.refresh_dashboard(force=True)
        self.summary_refresh_requested.emit()
