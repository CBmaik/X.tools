"""BI 预览子页：页头 + 与邮件页共用的项目/迭代筛选。"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtGui import QShowEvent
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from components.bi.bi_scope_filter import BiScopeFilterBar, BiScopeFilterController
from components.bi.bi_ui_context import build_trend_summary_context, build_work_item_summary_context
from components.http.alm_surface_styles import (
    alm_page_header_label_style,
    alm_page_header_style,
    workspace_body_style,
)
from utils.style_manager import global_style_manager


class BiPreviewWorkspacePage(QWidget):
    summary_refresh_requested = pyqtSignal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        page_title: str,
        main_window: QWidget | None = None,
        filter_controller: BiScopeFilterController,
        include_trend_charts: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BiPreviewWorkspacePage")
        self._main_window = main_window
        self._filter_controller = filter_controller
        self._include_trend_charts = bool(include_trend_charts)
        self._include_member_filter = not include_trend_charts
        self._trend_panel = None
        self._trend_refresh_timer = QTimer(self)
        self._trend_refresh_timer.setSingleShot(True)
        self._trend_refresh_timer.setInterval(0)
        self._trend_refresh_timer.timeout.connect(self._do_refresh_trend_charts)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_page_header(page_title))

        body = QWidget(self)
        body.setObjectName("AppWorkspaceBody")
        body.setStyleSheet(workspace_body_style())
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 18, 18, 18)
        body_layout.setSpacing(14)

        self._filter_bar = BiScopeFilterBar(
            body,
            include_created_date=False,
            sprint_multi_select=not self._include_member_filter,
            include_member_filter=self._include_member_filter,
            include_sprint_filter=not self._include_member_filter,
            include_work_item_created_period=self._include_member_filter,
        )
        filter_controller.register_bar(self._filter_bar)
        body_layout.addWidget(self._filter_bar, 0)

        if self._include_trend_charts or self._include_member_filter:
            from components.bi.bi_metric_trend_panel import BiMetricTrendPanel
            from components.custom_scroll_area import CustomScrollArea

            scroll = CustomScrollArea(body)
            scroll.setObjectName("BiMetricTrendScroll")
            trend_source = "work_item" if self._include_member_filter else "defect"
            self._trend_panel = BiMetricTrendPanel(
                scroll,
                filter_controller=filter_controller,
                trend_source=trend_source,
            )
            scroll.setWidget(self._trend_panel)
            body_layout.addWidget(scroll, 1)

            filter_controller.filters_changed.connect(self._schedule_trend_refresh)
            if self._include_member_filter:
                filter_controller.work_item_members_changed.connect(self._schedule_trend_refresh)
                filter_controller.work_item_period_changed.connect(self._schedule_trend_refresh)
            elif self._include_trend_charts:
                filter_controller.preview_scope_changed.connect(self._schedule_trend_refresh)
            self._schedule_trend_refresh()
        else:
            body_layout.addStretch(1)

        layout.addWidget(body, 1)
        self.apply_theme()

    def _build_page_header(self, title: str) -> QWidget:
        host = self._main_window
        if host is not None and hasattr(host, "_build_header"):
            return host._build_header(title)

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

    def _schedule_trend_refresh(self) -> None:
        if self._trend_panel is not None:
            self._trend_refresh_timer.start()

    def _do_refresh_trend_charts(self) -> None:
        if self._trend_panel is not None:
            self._trend_panel.refresh()
        if self._trend_panel is not None:
            self.summary_refresh_requested.emit()

    def ai_summary_context(self) -> dict:
        visible_keys = (
            self._trend_panel.visible_metric_keys
            if self._trend_panel is not None
            else set()
        )
        if self._include_member_filter:
            return build_work_item_summary_context(
                filter_controller=self._filter_controller,
                visible_keys=visible_keys,
            )
        return build_trend_summary_context(
            filter_controller=self._filter_controller,
            visible_keys=visible_keys,
        )

    def apply_metric_visibility(
        self,
        visible_keys: set[str],
        *,
        ordered_keys: list[str] | None = None,
    ) -> None:
        if self._trend_panel is not None:
            self._trend_panel.apply_metric_visibility(visible_keys, ordered_keys=ordered_keys)
        if self._trend_panel is not None:
            self.summary_refresh_requested.emit()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if self._trend_panel is not None:
            self._schedule_trend_refresh()

    def apply_theme(self) -> None:
        self.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        header = self.findChild(QWidget, "AppPageHeader")
        if header is not None:
            header.setStyleSheet(alm_page_header_style())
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
        if self._trend_panel is not None:
            self._trend_panel.apply_theme()
