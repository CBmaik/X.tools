"""BI 工作区右侧页面。"""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QShowEvent
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from components.bi.bi_metric_grid import BiMetricGrid
from components.bi.bi_metric_types import BiMetricValue
from components.bi.bi_scope_filter import BiScopeFilterBar, BiScopeFilterController
from components.http.alm_surface_styles import (
    alm_page_header_label_style,
    alm_page_header_style,
    workspace_body_style,
)
from utils.style_manager import global_style_manager


class BiWorkspacePage(QWidget):
    """BI 工作区：标题栏 + 项目/迭代/创建日期筛选 + 指标卡片区。"""

    summary_refresh_requested = pyqtSignal()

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
        self._filter_controller.filters_changed.connect(self.refresh_dashboard)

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

    def _build_page_header(self, title: str) -> QWidget:
        host = self._main_window
        if host is not None and hasattr(host, "_build_header"):
            return host._build_header(title)

        from PyQt6.QtWidgets import QHBoxLayout, QLabel
        from components.common.app_page_header import AppPageHeader

        header = AppPageHeader(self, main_window=self._main_window)
        header.setStyleSheet(alm_page_header_style())
        row = QHBoxLayout(header)
        row.setContentsMargins(12, 4, 4, 4)
        label = QLabel(title)
        label.setObjectName("AppPageHeaderLabel")
        label.setStyleSheet(alm_page_header_label_style())
        row.addWidget(label)
        row.addStretch(1)
        return header

    def apply_theme(self) -> None:
        self.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        header = self.findChild(QWidget, "AppPageHeader")
        if header is not None:
            header.setStyleSheet(alm_page_header_style())
            from PyQt6.QtWidgets import QLabel

            header_label = header.findChild(QLabel, "AppPageHeaderLabel")
            if header_label is not None:
                header_label.setStyleSheet(alm_page_header_label_style())
            host = self._main_window
            if host is not None and hasattr(host, "_refresh_app_page_header_window_controls"):
                host._refresh_app_page_header_window_controls(header)
        body = self.findChild(QWidget, "AppWorkspaceBody")
        if body is not None:
            body.setStyleSheet(workspace_body_style())
        self._filter_bar.apply_theme()
        self._metric_grid.apply_theme()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        self.summary_refresh_requested.emit()

    def ai_summary_context(
        self,
    ) -> tuple[dict[str, str], set[str], dict[str, BiMetricValue]]:
        return (
            self._metric_grid.current_filters or self.selected_filters(),
            self._metric_grid.visible_metric_keys,
            self._metric_grid.current_metric_values,
        )

    def invalidate_scope_cache(self) -> None:
        self._filter_controller.invalidate_scope_cache()

    def refresh_scope_options_on_page_switch(self) -> bool:
        return self._filter_controller.refresh_scope_options_on_page_switch()

    def refresh_dashboard(self) -> None:
        self._metric_grid.refresh_metrics(self.selected_filters())

    def apply_metric_visibility(
        self,
        visible_keys: set[str],
        *,
        ordered_keys: list[str] | None = None,
    ) -> None:
        self._metric_grid.apply_metric_visibility(visible_keys, ordered_keys=ordered_keys)
        self.summary_refresh_requested.emit()

    def refresh_defect_count(self) -> None:
        self.refresh_dashboard()

    def refresh_scope_options(self, *, force: bool = False) -> None:
        self._filter_controller.refresh_scope_options(force=force)

    def refresh_sprint_options(self) -> None:
        self._filter_controller.refresh_scope_options(force=True)

    def selected_project(self) -> dict[str, str]:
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
        return self._filter_controller.selected_filters()

    def selected_scope(self) -> dict[str, str]:
        return self._filter_controller.selected_scope()

    def refresh_project_options(self) -> None:
        self.refresh_scope_options(force=True)
