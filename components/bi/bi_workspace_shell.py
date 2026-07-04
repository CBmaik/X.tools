"""BI 右侧内容壳：按左侧预览卡片切换，筛选状态在各子页共用。"""

from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from components.bi.bi_metric_ai_summary_card import BiMetricAiSummaryCard
from components.bi.bi_metric_ai_summary_controller import BiMetricAiSummaryController
from components.bi.bi_preview_workspace_page import BiPreviewWorkspacePage
from components.bi.bi_metric_visibility import (
    BI_METRIC_VISIBILITY_SCOPES,
    BiMetricVisibilityController,
)
from components.bi.bi_scope_filter import BiScopeFilterController
from components.bi.bi_workspace_page import BiWorkspacePage
from utils.style_manager import global_style_manager

BI_PREVIEW_EMAIL_INDEX = 0
BI_PREVIEW_HEADERS_LEFT_INDEX = 1
BI_PREVIEW_WORK_ITEM_LEFT_INDEX = 2
_BI_PREVIEW_PLACEHOLDER_TITLES = ("缺陷可视化数据", "工作项可视化数据")


class BiWorkspaceShell(QWidget):
    """右侧堆叠：邮件指标页 + 带共用项目/迭代筛选的预览页。"""

    def __init__(self, parent: QWidget | None = None, *, main_window: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BiWorkspaceShell")
        self._main_window = main_window
        self._filter_controller = BiScopeFilterController(self)
        self._visibility_controller = BiMetricVisibilityController(self)
        self._visibility_controller.visibility_changed.connect(self._on_metric_visibility_changed)
        self._visibility_controller.order_changed.connect(self._on_metric_order_changed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._stack = QStackedWidget(self)
        layout.addWidget(self._stack)

        self._email_page = BiWorkspacePage(
            self,
            main_window=main_window,
            filter_controller=self._filter_controller,
        )
        self._stack.addWidget(self._email_page)

        self._preview_pages: list[BiPreviewWorkspacePage] = []
        for index, title in enumerate(_BI_PREVIEW_PLACEHOLDER_TITLES):
            page = BiPreviewWorkspacePage(
                self,
                page_title=title,
                main_window=main_window,
                filter_controller=self._filter_controller,
                include_trend_charts=index == 0,
            )
            self._preview_pages.append(page)
            self._stack.addWidget(page)

        self._stack.setCurrentIndex(BI_PREVIEW_EMAIL_INDEX)

        self._email_summary_card = BiMetricAiSummaryCard(compact=True)
        self._email_summary_controller = BiMetricAiSummaryController(self._email_summary_card, self)
        self._email_page.summary_refresh_requested.connect(self._schedule_email_ai_summary)

        self._headers_summary_card = BiMetricAiSummaryCard(compact=True)
        self._headers_summary_controller = BiMetricAiSummaryController(self._headers_summary_card, self)
        if self._preview_pages:
            self._preview_pages[0].summary_refresh_requested.connect(self._schedule_headers_ai_summary)

        self._work_item_summary_card = BiMetricAiSummaryCard(compact=True)
        self._work_item_summary_controller = BiMetricAiSummaryController(
            self._work_item_summary_card,
            self,
        )
        if len(self._preview_pages) > 1:
            self._preview_pages[1].summary_refresh_requested.connect(
                self._schedule_work_item_ai_summary
            )

        for scope in BI_METRIC_VISIBILITY_SCOPES:
            self._apply_metric_visibility(
                scope,
                self._visibility_controller.visible_keys(scope),
                self._visibility_controller.ordered_visible_keys(scope),
            )

    def shutdown(self) -> None:
        if getattr(self, "_runtime_shutdown_done", False):
            return
        self._runtime_shutdown_done = True
        self._email_summary_controller.shutdown()
        self._headers_summary_controller.shutdown()
        self._work_item_summary_controller.shutdown()

    @property
    def visibility_controller(self) -> BiMetricVisibilityController:
        return self._visibility_controller

    @property
    def headers_preview_page(self) -> BiPreviewWorkspacePage | None:
        return self._preview_pages[0] if self._preview_pages else None

    @property
    def work_item_preview_page(self) -> BiPreviewWorkspacePage | None:
        return self._preview_pages[1] if len(self._preview_pages) > 1 else None

    def wire_left_panel(self, left_panel) -> None:
        self.wire_left_panel_metric_visibility(left_panel)
        self._wire_member_search()
        self._filter_controller.refresh_scope_options()
        if hasattr(left_panel, "set_card_body_widget"):
            left_panel.set_card_body_widget(BI_PREVIEW_EMAIL_INDEX, self._email_summary_card)
            left_panel.set_card_body_widget(
                BI_PREVIEW_HEADERS_LEFT_INDEX,
                self._headers_summary_card,
            )
            left_panel.set_card_body_widget(
                BI_PREVIEW_WORK_ITEM_LEFT_INDEX,
                self._work_item_summary_card,
            )
        QTimer.singleShot(0, self._schedule_email_ai_summary)
        QTimer.singleShot(0, self._schedule_headers_ai_summary)
        QTimer.singleShot(0, self._schedule_work_item_ai_summary)

    def _wire_member_search(self) -> None:
        host = self._main_window
        if host is None or not hasattr(host, "_start_alm_member_search"):
            return
        self._filter_controller.bind_member_search(
            lambda keyword, dropdown, label: host._start_alm_member_search(keyword, dropdown, label)
        )
        alm_panel = getattr(host, "_alm_filter_panel", None)
        if alm_panel is None:
            return
        user_groups: list[dict[str, str]] = []
        if hasattr(alm_panel, "_user_group_records"):
            for record in alm_panel._user_group_records:
                user_groups.append(
                    {
                        "name": str(record.get("name", "")).strip(),
                        "uuid": str(record.get("uuid", "")).strip(),
                        "members": list(
                            alm_panel.member_uuids_for_user_group(str(record.get("uuid", "")).strip())
                        ),
                    }
                )
        if user_groups:
            self._filter_controller.set_user_group_records(user_groups)

    def wire_left_panel_metric_visibility(self, left_panel) -> None:
        from components.common.icon_button import IconButton

        controller = self._visibility_controller
        for index, scope in enumerate(BI_METRIC_VISIBILITY_SCOPES):
            button = IconButton(IconButton.ICON_FILTER, left_panel)
            button.setObjectName("BiMetricVisibilityButton")
            button.setFixedSize(22, 22)
            button.set_icon_size(11)
            button.setToolTip("显示指标")
            button.clicked.connect(
                lambda _checked=False, anchor=button, page_scope=scope: controller.show_menu(
                    anchor,
                    page_scope,
                )
            )
            button.refresh_theme()
            if hasattr(left_panel, "set_card_corner_button"):
                left_panel.set_card_corner_button(index, button)

    def _schedule_email_ai_summary(self) -> None:
        self._email_summary_controller.schedule_refresh(
            context_provider=self._build_email_ai_summary_context,
        )

    def _build_email_ai_summary_context(self) -> dict:
        from components.bi.bi_ui_context import build_email_summary_context

        filters, visible_keys, values = self._email_page.ai_summary_context()
        return build_email_summary_context(
            filters=filters,
            visible_keys=visible_keys,
            values=values,
        )

    def _schedule_headers_ai_summary(self) -> None:
        page = self.headers_preview_page
        if page is None:
            return
        self._headers_summary_controller.schedule_refresh(
            context_provider=page.ai_summary_context,
        )

    def _schedule_work_item_ai_summary(self) -> None:
        page = self.work_item_preview_page
        if page is None:
            return
        self._work_item_summary_controller.schedule_refresh(
            context_provider=page.ai_summary_context,
        )

    def _on_metric_visibility_changed(self, scope: str, visible_keys: set[str]) -> None:
        self._apply_metric_layout(scope, visible_keys)

    def _on_metric_order_changed(self, scope: str) -> None:
        visible_keys = self._visibility_controller.visible_keys(scope)
        self._apply_metric_layout(scope, visible_keys)

    def _apply_metric_layout(self, scope: str, visible_keys: set[str]) -> None:
        ordered_keys = self._visibility_controller.ordered_visible_keys(scope)
        self._apply_metric_visibility(scope, visible_keys, ordered_keys)

    def _apply_metric_visibility(
        self,
        scope: str,
        visible_keys: set[str],
        ordered_keys: list[str] | None = None,
    ) -> None:
        token = str(scope or "").strip()
        if token == "email":
            self._email_page.apply_metric_visibility(visible_keys, ordered_keys=ordered_keys)
            return
        if token == "headers" and self._preview_pages:
            self._preview_pages[0].apply_metric_visibility(visible_keys, ordered_keys=ordered_keys)
            return
        if token == "params" and len(self._preview_pages) > 1:
            self._preview_pages[1].apply_metric_visibility(visible_keys, ordered_keys=ordered_keys)

    @property
    def email_page(self) -> BiWorkspacePage:
        return self._email_page

    @property
    def filter_controller(self) -> BiScopeFilterController:
        return self._filter_controller

    def show_preview_index(self, index: int) -> None:
        if self._stack.count() <= 0:
            return
        bounded = max(0, min(int(index), self._stack.count() - 1))
        self._stack.setCurrentIndex(bounded)
        self._filter_controller.sync_all_bars()
        if bounded == 2:
            self._filter_controller.refresh_work_item_period_options()
            QTimer.singleShot(0, self._schedule_work_item_ai_summary)

    def apply_theme(self) -> None:
        self.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        self._email_summary_card.apply_theme()
        self._headers_summary_card.apply_theme()
        self._work_item_summary_card.apply_theme()
        self._email_page.apply_theme()
        for page in self._preview_pages:
            page.apply_theme()
