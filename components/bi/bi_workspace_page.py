"""BI 工作区右侧页面。"""

from __future__ import annotations

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QShowEvent
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from components.bi.bi_metric_grid import BiMetricGrid
from components.bi.bi_metric_types import BiMetricValue
from components.bi.bi_scope_filter import BiScopeFilterBar, BiScopeFilterController
from components.alm.http.alm_surface_styles import workspace_body_style
from components.common.app_page_chrome import (
    apply_workspace_page_chrome_theme,
    build_app_page_header,
)
from utils.style_manager import global_style_manager


class BiWorkspacePage(QWidget):
    """BI 工作区：标题栏 + 项目/迭代/创建日期筛选 + 指标卡片区。"""

    summary_refresh_requested = pyqtSignal()

    _FILTER_REFRESH_DEBOUNCE_MS = 100

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        main_window: QWidget | None = None,
        filter_controller: BiScopeFilterController | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiWorkspacePage")
        self.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        self._main_window = main_window
        self._filter_controller = filter_controller or BiScopeFilterController(self)
        self._filter_controller.filters_changed.connect(self._on_filters_changed)

        self._filter_refresh_timer = QTimer(self)
        self._filter_refresh_timer.setSingleShot(True)
        self._filter_refresh_timer.setInterval(self._FILTER_REFRESH_DEBOUNCE_MS)
        self._filter_refresh_timer.timeout.connect(self._flush_filter_refresh)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_page_header("系统测试反馈邮件"))

        body = QWidget(self)
        body.setObjectName("AppWorkspaceBody")
        body.setStyleSheet(workspace_body_style())
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(14)

        self._filter_bar = BiScopeFilterBar(body, include_created_date=True, include_creator_filter=True)
        self._filter_controller.register_bar(self._filter_bar)
        body_layout.addWidget(self._filter_bar, 0)

        self._metric_grid = BiMetricGrid(body)
        body_layout.addWidget(self._metric_grid, 0)
        self._metric_grid.metrics_refreshed.connect(self.summary_refresh_requested.emit)
        body_layout.addStretch(1)

        layout.addWidget(body, 1)
        self.apply_theme()

    @property
    def filter_controller(self) -> BiScopeFilterController:
        return self._filter_controller

    @property
    def filter_bar(self) -> BiScopeFilterBar:
        return self._filter_bar

    def activate_filters(self) -> None:
        """切到本页时锚定筛选条，避免读到逃逸等其它页的 active bar。"""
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
        self._filter_bar.apply_theme()
        self._metric_grid.apply_theme()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self.activate_filters()
        self.refresh_dashboard(force=True)
        self.summary_refresh_requested.emit()

    def _bi_shell(self):
        parent = self.parent()
        while parent is not None:
            if hasattr(parent, "mark_dirty") and hasattr(parent, "current_preview_index"):
                return parent
            parent = parent.parent()
        return None

    def _on_filters_changed(self) -> None:
        if not self.isVisible():
            shell = self._bi_shell()
            if shell is not None:
                shell.mark_dirty({0})
            return
        self.activate_filters()
        self._filter_refresh_timer.start()

    def _flush_filter_refresh(self) -> None:
        if not self.isVisible():
            return
        self.refresh_dashboard(force=True)

    def ai_summary_context(
        self,
    ) -> tuple[dict[str, str], set[str], dict[str, BiMetricValue]]:
        self.activate_filters()
        return (
            self._metric_grid.current_filters or self.selected_filters(),
            self._metric_grid.visible_metric_keys,
            self._metric_grid.current_metric_values,
        )

    def invalidate_scope_cache(self) -> None:
        self._filter_controller.invalidate_scope_cache()

    def refresh_scope_options_on_page_switch(self) -> bool:
        return self._filter_controller.refresh_scope_options_on_page_switch()

    def refresh_dashboard(self, *, force: bool = False) -> None:
        self.activate_filters()
        self._metric_grid.refresh_metrics(self.selected_filters(), force=force)

    def apply_metric_visibility(
        self,
        visible_keys: set[str],
        *,
        ordered_keys: list[str] | None = None,
    ) -> None:
        self._metric_grid.apply_metric_visibility(visible_keys, ordered_keys=ordered_keys)
        self.summary_refresh_requested.emit()

    def refresh_defect_count(self) -> None:
        self.refresh_dashboard(force=True)

    def refresh_scope_options(self, *, force: bool = False) -> None:
        self._filter_controller.refresh_scope_options(force=force)

    def refresh_sprint_options(self) -> None:
        self._filter_controller.refresh_scope_options(force=True)

    def selected_project(self) -> dict[str, str]:
        self.activate_filters()
        return self._filter_controller.selected_project()

    def selected_sprint(self) -> dict[str, str]:
        filters = self.selected_filters()
        return {
            "sprint_uuid": filters.get("sprint_uuid", ""),
            "sprint_name": filters.get("sprint_name", ""),
        }

    def selected_created_date_range(self) -> tuple[str, str]:
        filters = self.selected_filters()
        return filters.get("created_start", ""), filters.get("created_end", "")

    def selected_filters(self) -> dict[str, str]:
        return self._filter_controller.selected_filters(source_bar=self._filter_bar)

    def selected_scope(self) -> dict[str, str]:
        return dict(self.selected_filters())

    def refresh_project_options(self) -> None:
        self.refresh_scope_options(force=True)
