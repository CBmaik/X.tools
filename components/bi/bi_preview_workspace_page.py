"""BI 预览子页：页头 + 与邮件页共用的项目/迭代筛选。"""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal, QTimer
from PyQt6.QtGui import QShowEvent
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from components.bi.bi_scope_filter import BiScopeFilterBar, BiScopeFilterController
from components.bi.bi_ui_context import build_trend_summary_context, build_work_item_summary_context
from components.alm.http.alm_surface_styles import workspace_body_style
from components.common.app_page_chrome import (
    apply_workspace_page_chrome_theme,
    build_app_page_header,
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
        self._trend_refresh_timer.setInterval(250)
        self._trend_refresh_timer.timeout.connect(self._do_refresh_trend_charts)
        self._force_next_refresh = False
        self._shell_page_index = 1 if include_trend_charts else 2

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
                source_bar=self._filter_bar,
            )
            scroll.setWidget(self._trend_panel)
            body_layout.addWidget(scroll, 1)

            filter_controller.filters_changed.connect(self._schedule_trend_refresh)
            if self._include_member_filter:
                filter_controller.work_item_members_changed.connect(self._schedule_trend_refresh)
                filter_controller.work_item_period_changed.connect(self._schedule_trend_refresh)
            elif self._include_trend_charts:
                filter_controller.preview_scope_changed.connect(self._schedule_trend_refresh)
            self._schedule_trend_refresh(force=True)
        else:
            body_layout.addStretch(1)

        layout.addWidget(body, 1)
        self.apply_theme()

    @property
    def filter_bar(self) -> BiScopeFilterBar:
        return self._filter_bar

    def activate_filters(self) -> None:
        """切到本页时锚定筛选条。"""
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

    def _bi_shell(self):
        parent = self.parent()
        while parent is not None:
            if hasattr(parent, "mark_dirty") and hasattr(parent, "current_preview_index"):
                return parent
            parent = parent.parent()
        return None

    def _schedule_trend_refresh(self, *args, force: bool = False) -> None:
        _ = args
        self._force_next_refresh = True
        if not self.isVisible():
            shell = self._bi_shell()
            if shell is not None:
                shell.mark_dirty({int(self._shell_page_index)})
            return
        self.activate_filters()
        if self._trend_panel is not None:
            self._trend_refresh_timer.start()

    def _do_refresh_trend_charts(self) -> None:
        force = bool(self._force_next_refresh)
        self._force_next_refresh = False
        self.activate_filters()
        if self._trend_panel is not None:
            self._trend_panel.refresh(force=force)
            self.summary_refresh_requested.emit()

    def refresh_trends(self, *, force: bool = False) -> None:
        if self._trend_panel is None:
            return
        self.activate_filters()
        if force:
            self._force_next_refresh = True
            self._trend_refresh_timer.stop()
            self._do_refresh_trend_charts()
            return
        self._schedule_trend_refresh(force=True)

    def ai_summary_context(self) -> dict:
        self.activate_filters()
        visible_keys = (
            self._trend_panel.visible_metric_keys
            if self._trend_panel is not None
            else set()
        )
        if self._include_member_filter:
            return build_work_item_summary_context(
                filter_controller=self._filter_controller,
                visible_keys=visible_keys,
                source_bar=self._filter_bar,
            )
        return build_trend_summary_context(
            filter_controller=self._filter_controller,
            visible_keys=visible_keys,
            source_bar=self._filter_bar,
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
        self.activate_filters()
        if self._trend_panel is not None:
            self._schedule_trend_refresh(force=True)

    def apply_theme(self) -> None:
        apply_workspace_page_chrome_theme(self)
        self._filter_bar.apply_theme()
        if self._trend_panel is not None:
            self._trend_panel.apply_theme()
