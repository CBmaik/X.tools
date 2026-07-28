"""BI 右侧内容壳：按左侧预览卡片切换，筛选状态在各子页共用。"""

from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from components.bi.bi_escape_rate_page import BiEscapeRatePage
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
BI_PREVIEW_ESCAPE_LEFT_INDEX = 3
_BI_PREVIEW_PLACEHOLDER_TITLES = ("缺陷可视化数据", "工作项可视化数据")


class BiWorkspaceShell(QWidget):
    """右侧堆叠：邮件指标页 + 带共用项目/迭代筛选的预览页。"""

    def __init__(self, parent: QWidget | None = None, *, main_window: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BiWorkspaceShell")
        self._main_window = main_window
        self._dirty_flags: set[int] = {
            BI_PREVIEW_EMAIL_INDEX,
            BI_PREVIEW_HEADERS_LEFT_INDEX,
            BI_PREVIEW_WORK_ITEM_LEFT_INDEX,
            BI_PREVIEW_ESCAPE_LEFT_INDEX,
        }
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

        self._escape_rate_page = BiEscapeRatePage(
            self,
            main_window=main_window,
            filter_controller=self._filter_controller,
        )
        self._stack.addWidget(self._escape_rate_page)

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

        self._escape_summary_card = BiMetricAiSummaryCard(compact=True)
        self._escape_summary_controller = BiMetricAiSummaryController(
            self._escape_summary_card,
            self,
        )
        self._escape_rate_page.summary_refresh_requested.connect(self._schedule_escape_ai_summary)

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

        filter_loader = getattr(self._filter_controller, "_async_loader", None)
        if filter_loader is not None and hasattr(filter_loader, "shutdown"):
            try:
                filter_loader.shutdown()
            except Exception:
                pass
        if hasattr(self._filter_controller, "invalidate_scope_cache"):
            self._filter_controller.invalidate_scope_cache()

        for page in (
            self._email_page,
            *self._preview_pages,
            self._escape_rate_page,
        ):
            self._shutdown_bi_page_loaders(page)

        self._email_summary_controller.shutdown()
        self._headers_summary_controller.shutdown()
        self._work_item_summary_controller.shutdown()
        self._escape_summary_controller.shutdown()

    @staticmethod
    def _shutdown_bi_page_loaders(page) -> None:
        if page is None:
            return
        for attr in (
            "_metric_grid",
            "_grid",
            "_trend_panel",
            "_chart_panel",
            "_async_loader",
        ):
            widget = getattr(page, attr, None)
            if widget is None:
                continue
            if hasattr(widget, "_refresh_generation"):
                try:
                    widget._refresh_generation = int(getattr(widget, "_refresh_generation", 0)) + 1
                except Exception:
                    pass
            loader = widget if attr == "_async_loader" else getattr(widget, "_async_loader", None)
            if loader is not None and hasattr(loader, "shutdown"):
                try:
                    loader.shutdown()
                except Exception:
                    pass
            for nested_attr in ("_metric_grid", "_grid", "_trend_panel", "_chart_panel"):
                nested = getattr(widget, nested_attr, None)
                if nested is None:
                    continue
                if hasattr(nested, "_refresh_generation"):
                    try:
                        nested._refresh_generation = int(
                            getattr(nested, "_refresh_generation", 0)
                        ) + 1
                    except Exception:
                        pass
                nested_loader = getattr(nested, "_async_loader", None)
                if nested_loader is not None and hasattr(nested_loader, "shutdown"):
                    try:
                        nested_loader.shutdown()
                    except Exception:
                        pass

    @property
    def visibility_controller(self) -> BiMetricVisibilityController:
        return self._visibility_controller

    @property
    def headers_preview_page(self) -> BiPreviewWorkspacePage | None:
        return self._preview_pages[0] if self._preview_pages else None

    @property
    def work_item_preview_page(self) -> BiPreviewWorkspacePage | None:
        return self._preview_pages[1] if len(self._preview_pages) > 1 else None

    @property
    def escape_rate_page(self) -> BiEscapeRatePage:
        return self._escape_rate_page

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
            left_panel.set_card_body_widget(
                BI_PREVIEW_ESCAPE_LEFT_INDEX,
                self._escape_summary_card,
            )
        QTimer.singleShot(0, self._schedule_email_ai_summary)
        QTimer.singleShot(0, self._schedule_headers_ai_summary)
        QTimer.singleShot(0, self._schedule_work_item_ai_summary)
        QTimer.singleShot(0, self._schedule_escape_ai_summary)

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
        from components.alm.ui.line_icon_button import IconButton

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

    def _schedule_escape_ai_summary(self) -> None:
        self._escape_summary_controller.schedule_refresh(
            context_provider=self._build_escape_ai_summary_context,
        )

    def _build_escape_ai_summary_context(self) -> dict:
        return self._escape_rate_page.ai_summary_context()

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
            return
        if token == "escape":
            self._escape_rate_page.apply_metric_visibility(visible_keys, ordered_keys=ordered_keys)

    @property
    def email_page(self) -> BiWorkspacePage:
        return self._email_page

    @property
    def filter_controller(self) -> BiScopeFilterController:
        return self._filter_controller

    def current_preview_index(self) -> int:
        return int(self._stack.currentIndex())

    def mark_dirty(self, indices: set[int] | list[int] | tuple[int, ...] | None = None) -> None:
        flags = getattr(self, "_dirty_flags", None)
        if flags is None:
            self._dirty_flags = set()
            flags = self._dirty_flags
        if indices is None:
            flags.update(
                (
                    BI_PREVIEW_EMAIL_INDEX,
                    BI_PREVIEW_HEADERS_LEFT_INDEX,
                    BI_PREVIEW_WORK_ITEM_LEFT_INDEX,
                    BI_PREVIEW_ESCAPE_LEFT_INDEX,
                )
            )
            return
        for index in indices:
            flags.add(int(index))

    def consume_dirty(self, index: int) -> bool:
        token = int(index)
        if token in self._dirty_flags:
            self._dirty_flags.discard(token)
            return True
        return False

    def clear_trend_signatures(self) -> None:
        for page in self._preview_pages:
            panel = getattr(page, "_trend_panel", None)
            if panel is not None and hasattr(panel, "clear_refresh_signature"):
                panel.clear_refresh_signature()
        escape_panel = getattr(self._escape_rate_page, "_chart_panel", None)
        if escape_panel is not None and hasattr(escape_panel, "clear_refresh_signature"):
            escape_panel.clear_refresh_signature()

    def invalidate_data(self, reason: str = "") -> None:
        try:
            from components.bi.bi_metrics_resolver import invalidate_bi_metrics_cache

            invalidate_bi_metrics_cache()
        except ImportError:
            pass
        self._filter_controller.invalidate_scope_cache()
        self.clear_trend_signatures()
        self.mark_dirty()
        _ = reason

    def refresh_scope_options_if_needed(self, *, force: bool = False) -> None:
        if force:
            self._filter_controller.refresh_scope_options(force=True)
            return
        self._filter_controller.refresh_scope_options_on_page_switch()

    def refresh_visible_page(self, *, force: bool = True) -> None:
        index = self.current_preview_index()
        if force:
            self._dirty_flags.discard(index)
        elif not self.consume_dirty(index):
            return
        if index == BI_PREVIEW_EMAIL_INDEX:
            self._email_page.refresh_dashboard(force=True)
            return
        if index == BI_PREVIEW_ESCAPE_LEFT_INDEX:
            self._escape_rate_page.refresh_dashboard(force=True)
            return
        preview_offset = index - 1
        if 0 <= preview_offset < len(self._preview_pages):
            self._preview_pages[preview_offset].refresh_trends(force=True)

    def show_preview_index(self, index: int) -> None:
        if self._stack.count() <= 0:
            return
        bounded = max(0, min(int(index), self._stack.count() - 1))
        self._stack.setCurrentIndex(bounded)
        self._filter_controller.sync_all_bars()
        if bounded == BI_PREVIEW_EMAIL_INDEX:
            self._email_page.activate_filters()
            QTimer.singleShot(0, self._schedule_email_ai_summary)
        elif bounded == BI_PREVIEW_HEADERS_LEFT_INDEX:
            if self._preview_pages:
                self._preview_pages[0].activate_filters()
            QTimer.singleShot(0, self._schedule_headers_ai_summary)
        elif bounded == BI_PREVIEW_WORK_ITEM_LEFT_INDEX:
            if len(self._preview_pages) > 1:
                self._preview_pages[1].activate_filters()
            self._filter_controller.refresh_work_item_period_options()
            QTimer.singleShot(0, self._schedule_work_item_ai_summary)
        elif bounded == BI_PREVIEW_ESCAPE_LEFT_INDEX:
            self._escape_rate_page.activate_filters()
            self._filter_controller.refresh_escape_period_options()
            self._filter_controller.refresh_escape_defect_filter_options()
            QTimer.singleShot(0, self._schedule_escape_ai_summary)
            # 年份已可用则立即刷图；否则等异步回填 filters_changed 再刷，避免「请先选择年份」
            if self._filter_controller.selected_escape_years():
                self.refresh_visible_page(force=True)
            return
        self.refresh_visible_page(force=True)

    def apply_theme(self) -> None:
        self.setStyleSheet(global_style_manager.get_style("window", "right_container"))
        self._email_summary_card.apply_theme()
        self._headers_summary_card.apply_theme()
        self._work_item_summary_card.apply_theme()
        self._escape_summary_card.apply_theme()
        self._email_page.apply_theme()
        self._escape_rate_page.apply_theme()
        for page in self._preview_pages:
            page.apply_theme()
