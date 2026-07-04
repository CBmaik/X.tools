from __future__ import annotations

import base64
import html
import json
import os
import re
import time
from datetime import datetime

from PyQt6.QtCore import QEvent, QTimer, Qt, QThreadPool, pyqtSignal, QAbstractEventDispatcher, QCoreApplication
from PyQt6.QtGui import QBrush, QColor, QCloseEvent, QHelpEvent, QIcon, QMouseEvent
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,

    QVBoxLayout,
    QWidget,
)


from components.common.alm_tab_button import AlmTabButton
from components.common.icon_button import IconButton as LineIconButton
from components.common.xiaotai_floating_icon import XiaotaiFloatingIcon
from components.common.alm_member_filter_panel import AlmMemberFilterPanel
from components.custom_scroll_area import CustomScrollArea
from components.http.alm_credentials_store import load_alm_credentials
from components.http.alm_browser_auth import AlmBrowserAuthTask
from components.http.alm_token_refresh import AlmTokenRefreshTask
from components.http.alm_request_worker import (
    ALM_POST_URL,
    ALM_STAMPS_BODY,
    ALM_STAMPS_URL,
    ALM_USER_SEARCH_URL,
    AlmRequestTask,
    build_alm_defect_request_body,
    build_alm_task_request_body,
    build_alm_user_search_body,
    normalize_authorization_header,
)
from components.http.alm_session_dialog import ALMLoginDialog
from components.http.alm_filter_store import (
    ALM_STATUS_OPTIONS,
    DEFAULT_CREATED_END,
    DEFAULT_CREATED_START,
    FILTER_CREATED_END_KEY,
    FILTER_CREATED_START_KEY,
    FILTER_STATUSES_BY_TAB_KEY,
    MEMBER_KIND_KEY,
    MEMBER_KIND_USER_GROUP,
    STATUS_TAB_DEFECTS,
    STATUS_TAB_TEST_CASES,
    STATUS_TAB_TEST_PLANS,
    STATUS_TAB_WORK_ITEMS,
    default_status_categories_for_tab,
    load_alm_filter_state,
    member_card_merge_keys,
    member_record_identity,
    normalize_member_record,
    save_alm_filter_state,
)
from components.http.http_request_log_popup import HttpRequestLogPopup
from sidebar import Sidebar
from utils.logger import global_logger
from utils.path_manager import global_path_manager
from utils.style_manager import global_style_manager
from utils.theme_manager import global_theme_manager
from window_base import WINDOW_CORNER_RADIUS, WindowBase

from main_window_alm import AlmPageMixin
from components.http.alm_background_scheduler import AlmBackgroundScheduler
from components.http.alm_poll_message_anchor import AlmPollMessageAnchor
from main_window_ai_mixin import AiPageMixin
from components.app_page_constants import (
    APP_PAGE_ALM,
    APP_PAGE_BI,
    APP_PAGE_FS,
    SIDEBAR_BTN_BI,
    SIDEBAR_BTN_FS,
)
from components.app_workspace_left_panel import build_workspace_left_panel
from components.fs_access_dialog import WorkspaceAccessDialog
from components.http.alm_list_styles import install_alm_table_tooltip_style
from components.http.alm_request_worker import ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS
from components.http.alm_ui_constants import (
    ALM_DATA_TABS,
    ALM_TAB_DEFECTS,
    ALM_TAB_LABELS,
    ALM_TAB_TEST_CASE,
    ALM_TAB_TEST_PLAN,
    ALM_TAB_WORK_ITEMS,
    AlmTaskRow,
    LEFT_PANEL_WIDTH,
    empty_alm_pagination_state,
)


class MainWindow(AlmPageMixin, AiPageMixin, WindowBase):
    def __init__(self, app_icon: QIcon | None = None):
        super().__init__()
        self.setObjectName("AppMainWindow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._window_corner_radius = WINDOW_CORNER_RADIUS
        self._tray_manager = None
        self.setWindowTitle("ST Frontend Preview")
        self.setMinimumSize(980, 640)
        self.resize(1220, 760)
        self.setStyleSheet(global_style_manager.get_style("window", "main_window"))
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        if app_icon and not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self._install_tooltip_style()

        self._alm_task_pool = QThreadPool.globalInstance()
        self._alm_tasks: list[AlmRequestTask] = []
        self._alm_stamps_tasks: list[AlmRequestTask] = []
        self._alm_member_search_tasks: list[AlmRequestTask] = []
        self._alm_auth_tasks: list[AlmBrowserAuthTask] = []
        self._alm_token_refresh_tasks: list[AlmTokenRefreshTask] = []
        self._alm_snapshot_tasks: list = []
        self._alm_db_load_tasks: list = []
        self._alm_auth_in_progress = False
        self._alm_token_refresh_in_progress = False
        self._alm_token_refresh_callbacks: list = []
        self._alm_retry_after_auth = False
        self._alm_current_user_fetch_in_progress = False
        self._alm_current_user_fetched_session = False
        self._alm_current_user_tasks: list = []
        self._alm_login_btn = None
        self._alm_preview_login_btn = None
        self.alm_status_label: QLabel | None = None
        self.alm_status_activity_dot: QWidget | None = None
        self.alm_result_table = None
        self.alm_defect_table = None
        self.alm_test_plan_table = None
        self.alm_test_plan_detail_table = None
        self._alm_test_plan_page_stack = None
        self._alm_test_plan_detail_plan_uuid: str | None = None
        self._alm_test_plan_detail_plan_row = None
        self._alm_test_plan_detail_tasks: list = []
        self._alm_test_plan_detail_loading_uuid: str | None = None
        self.alm_test_case_table = None
        self._alm_current_tab_index = ALM_TAB_WORK_ITEMS
        self._alm_filter_panel: AlmMemberFilterPanel | None = None
        self._alm_filter_btn: LineIconButton | None = None
        self._alm_toolbar_search = None
        self._alm_sync_btn: LineIconButton | None = None
        self._alm_sync_progress = None
        self._alm_tab_buttons: list[AlmTabButton] = []
        self._alm_content_stack: QStackedWidget | None = None
        self._alm_tab_buttons: list[AlmTabButton] = []
        self._alm_content_stack: QStackedWidget | None = None
        self._alm_left_cards_layout: QVBoxLayout | None = None
        self._alm_show_all_members_btn: QPushButton | None = None
        self._alm_members_count_label: QLabel | None = None
        self._alm_focused_member_identity: str | None = None
        self._alm_focused_member_record: dict[str, str] | None = None
        self._alm_focused_member_record: dict[str, str] | None = None
        self._alm_all_task_rows: list[AlmTaskRow] = []
        self._alm_all_defect_rows: list[AlmTaskRow] = []
        self._alm_all_test_plan_rows: list[AlmTaskRow] = []
        self._alm_all_test_case_rows: list[AlmTaskRow] = []
        self._alm_api_defect_rows: list[AlmTaskRow] = []
        self._alm_api_task_rows: list[AlmTaskRow] = []
        self._alm_api_member_roster = None
        self._alm_api_test_plan_rows: list[AlmTaskRow] = []
        self._alm_api_test_case_rows: list[AlmTaskRow] = []
        self._alm_api_test_case_member_roster = None
        self._alm_work_item_key_by_uuid: dict[str, str] = {}
        self._alm_work_item_detail_popup = None
        self._alm_work_item_detail_tasks: list = []
        self._alm_work_item_detail_loading_key: str | None = None
        self._alm_work_item_total_count: int | None = None
        self._alm_defect_total_count: int | None = None
        self._alm_test_plan_total_count: int | None = None
        self._alm_test_case_total_count: int | None = None
        self._alm_test_case_library_uuids: list[str] = list(ALM_DEFAULT_TEST_CASE_LIBRARY_UUIDS)
        self._alm_left_cards_host: QWidget | None = None
        self._alm_pending_filter_request = False
        self._alm_refresh_batch_queue: list[tuple[int, bool]] = []
        self._alm_refresh_batch_running = False
        self._alm_full_sync_running = False
        self._alm_full_sync_tab_index: int | None = None
        self._alm_full_sync_pages_fetched: dict[int, int] = {}
        self._alm_full_sync_ui_rows_shown: dict[int, int] = {}
        self._alm_full_sync_cache_dirty = False
        self._alm_full_sync_pending_tab: int | None = None
        self._alm_list_request_in_flight = False
        self._alm_statuses_by_tab: dict[int, list[str]] = {
            ALM_TAB_WORK_ITEMS: default_status_categories_for_tab(STATUS_TAB_WORK_ITEMS),
            ALM_TAB_DEFECTS: default_status_categories_for_tab(STATUS_TAB_DEFECTS),
            ALM_TAB_TEST_PLAN: default_status_categories_for_tab(STATUS_TAB_TEST_PLANS),
            ALM_TAB_TEST_CASE: default_status_categories_for_tab(STATUS_TAB_TEST_CASES),
        }
        self._alm_page_search_keyword = ""
        self._alm_created_dates_by_tab: dict[int, dict[str, str]] = {
            ALM_TAB_WORK_ITEMS: {"start": DEFAULT_CREATED_START, "end": DEFAULT_CREATED_END},
            ALM_TAB_DEFECTS: {"start": DEFAULT_CREATED_START, "end": DEFAULT_CREATED_END},
            ALM_TAB_TEST_PLAN: {"start": DEFAULT_CREATED_START, "end": DEFAULT_CREATED_END},
            ALM_TAB_TEST_CASE: {"start": DEFAULT_CREATED_START, "end": DEFAULT_CREATED_END},
        }
        self._alm_pagination_by_tab: dict[int, dict[str, bool | str]] = {
            ALM_TAB_WORK_ITEMS: empty_alm_pagination_state(),
            ALM_TAB_DEFECTS: empty_alm_pagination_state(),
            ALM_TAB_TEST_PLAN: empty_alm_pagination_state(),
            ALM_TAB_TEST_CASE: empty_alm_pagination_state(),
        }
        self._alm_seen_row_keys: dict[int, set[str]] = {
            ALM_TAB_WORK_ITEMS: set(),
            ALM_TAB_DEFECTS: set(),
            ALM_TAB_TEST_PLAN: set(),
            ALM_TAB_TEST_CASE: set(),
        }
        self._alm_table_scroll_hooked = False
        self._alm_defect_table_scroll_hooked = False
        self._alm_test_plan_table_scroll_hooked = False
        self._alm_test_case_table_scroll_hooked = False
        self._alm_defect_table_scroll_hooked = False
        self._alm_stamps_retry_pending = False
        self._alm_table_column_widths_restoring = False
        self._alm_table_column_widths_header_hooked = False
        self._alm_initial_data_loaded = False
        self._alm_online_state: bool | None = None
        self._alm_last_http_activity: dict | None = None
        self._alm_last_success_http_activity: dict | None = None
        self._alm_last_poll_attempt_mono: float | None = None
        self._alm_poll_interval_ms = 5 * 60 * 1000
        self._alm_background_scheduler = AlmBackgroundScheduler(
            poll_interval_ms=self._alm_poll_interval_ms,
            session_watch_interval_ms=30 * 1000,
            host=self,
            parent=self,
        )
        self._alm_poll_message_anchor = AlmPollMessageAnchor(parent=None)
        self._alm_background_scheduler_started = False
        self._workspace_pages_ready = {APP_PAGE_ALM}
        self._fs_page_unlocked = False
        self._init_alm_perf_helpers()

        root = QHBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(0)

        self.sidebar = Sidebar(self)
        root.addWidget(self.sidebar)

        self._main_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._main_splitter.setChildrenCollapsible(False)
        splitter = self._main_splitter
        root.addWidget(splitter, 1)

        self.left_stack = QStackedWidget(self)
        self.left_stack.setFixedWidth(LEFT_PANEL_WIDTH)
        self.left_stack.addWidget(self._build_alm_left_panel())
        _fs_workspace_preview_items = ["API interface", "Headers", "Params"]
        _bi_workspace_preview_items = ["系统测试反馈邮件", "缺陷可视化数据", "工作项可视化数据"]
        self._fs_left_panel = build_workspace_left_panel(
            self,
            "FS",
            _fs_workspace_preview_items,
            on_login_clicked=self._show_login_dialog,
        )
        self._bi_left_panel = build_workspace_left_panel(
            self,
            "BI",
            _bi_workspace_preview_items,
            show_login_button=False,
            selectable=True,
            default_index=0,
        )
        self.left_stack.addWidget(self._fs_left_panel)
        self.left_stack.addWidget(self._bi_left_panel)
        splitter.addWidget(self.left_stack)

        self.right_stack = QStackedWidget(self)
        self.right_stack.addWidget(self._build_mqtt_page())
        self.right_stack.addWidget(self._build_lazy_workspace_placeholder(APP_PAGE_FS))
        self.right_stack.addWidget(self._build_lazy_workspace_placeholder(APP_PAGE_BI))
        splitter.addWidget(self.right_stack)
        splitter.setSizes([LEFT_PANEL_WIDTH, 880])

        self.sidebar.set_mqtt_icon_clicked_callback(self._handle_alm_icon_clicked)
        self.sidebar.set_bi_icon_clicked_callback(self._on_bi_icon_clicked)
        self.sidebar.set_http_icon_clicked_callback(self._on_fs_icon_clicked)
        self.sidebar.set_log_icon_clicked_callback(self._show_http_request_log_popup)

        self.ai_floating_icon = XiaotaiFloatingIcon(self, host=self)
        self.ai_floating_icon.clicked.connect(self._toggle_xiaotai_chat)
        self.ai_floating_icon.show()
        QTimer.singleShot(0, self.ai_floating_icon.apply_saved_placement)
        self.ai_floating_icon.raise_()

        self._init_ai_page_state()
        global_theme_manager.theme_changed.connect(self._on_theme_changed)
        self._apply_window_theme()
        self._sync_alm_auth_status_label()
        self._alm_background_scheduler.tray_poll_finished.connect(
            self._on_tray_scheduled_poll_activity,
        )
        QTimer.singleShot(0, self._run_deferred_startup_tasks)

    def _run_deferred_startup_tasks(self) -> None:
        """首帧后执行：ALM 拉数、后台调度、小泰自主模块，不阻塞窗口构造与 show()。"""
        self._maybe_load_alm_data_on_startup()
        self._maybe_start_alm_background_scheduler()
        self._maybe_start_ai_autonomous()
        self.sync_window_chrome_buttons()
        QTimer.singleShot(1500, self._maybe_prefetch_bi_workspace_page)

    def _maybe_prefetch_bi_workspace_page(self) -> None:
        """空闲时预构建 BI 页，避免首次点击侧栏时同步构建卡顿。"""
        ready = getattr(self, "_workspace_pages_ready", {APP_PAGE_ALM})
        if APP_PAGE_BI in ready:
            return
        stack = getattr(self, "right_stack", None)
        if stack is not None and stack.currentIndex() == APP_PAGE_BI:
            return
        self._ensure_workspace_page_built(APP_PAGE_BI)

    def _maybe_start_alm_background_scheduler(self) -> None:
        scheduler = getattr(self, "_alm_background_scheduler", None)
        if scheduler is None or getattr(self, "_alm_background_scheduler_started", False):
            return
        self._alm_background_scheduler_started = True
        scheduler.start()

    def _install_tooltip_style(self) -> None:
        install_alm_table_tooltip_style()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if getattr(self, "_tray_manager", None) is not None and not self.isVisible():
            scheduler = getattr(self, "_alm_background_scheduler", None)
            if scheduler is not None:
                scheduler.on_tray_hidden()
            self._wake_gui_event_loop()
            self._catch_up_alm_poll_if_overdue()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if getattr(self, "_alm_tray_poll_ui_dirty", False) and hasattr(
            self, "_refresh_alm_ui_after_tray_poll"
        ):
            self._refresh_alm_ui_after_tray_poll()

    def _wake_gui_event_loop(self) -> None:
        scheduler = getattr(self, "_alm_background_scheduler", None)
        if scheduler is not None:
            scheduler._poke_gui_loop()
            return
        app = QCoreApplication.instance()
        if app is None:
            return
        dispatcher = QAbstractEventDispatcher.instance(app.thread())
        if dispatcher is not None:
            dispatcher.wakeUp()


    def _catch_up_alm_poll_if_overdue(self) -> None:
        scheduler = getattr(self, "_alm_background_scheduler", None)
        if scheduler is not None:
            scheduler.request_poll_if_overdue("tray-hide")

    def eventFilter(self, watched, event):  # noqa: N802
        if (
            watched is getattr(self, "alm_status_label", None)
            and event.type() in {QEvent.Type.Enter, QEvent.Type.ToolTip}
        ):
            scheduler = getattr(self, "_alm_background_scheduler", None)
            if scheduler is None or scheduler.poll_is_overdue():
                self._catch_up_alm_poll_if_overdue()
            self._refresh_alm_status_tooltip()
        if self._xiaotai_chat_handles_key(watched, event):
            return True
        return super().eventFilter(watched, event)

    def _on_theme_changed(self, _theme: str) -> None:
        self._apply_window_theme()

    def _apply_window_theme(self) -> None:
        self.setStyleSheet(global_style_manager.get_style("window", "main_window"))
        if hasattr(self, "sidebar"):
            self.sidebar._apply_theme_styles()
        from utils.theme_manager import global_theme_manager as _theme

        t = _theme.tokens
        if getattr(self, "left_stack", None) is not None:
            self.left_stack.setStyleSheet(f"background: {t.left_container_bg};")
        if getattr(self, "right_stack", None) is not None:
            self.right_stack.setStyleSheet(f"background: {t.right_container_bg};")
        for stack in (getattr(self, "left_stack", None), getattr(self, "right_stack", None)):
            if stack is None:
                continue
            for index in range(stack.count()):
                widget = stack.widget(index)
                if widget is None:
                    continue
                container_style = (
                    global_style_manager.get_style("window", "left_container")
                    if stack is self.left_stack
                    else global_style_manager.get_style("window", "right_container")
                )
                widget.setStyleSheet(container_style)
        splitter = getattr(self, "_main_splitter", None) or self.findChild(QSplitter)
        if splitter is not None:
            splitter.setStyleSheet(global_style_manager.splitter_handle_style())
        self._apply_alm_page_theme()
        if hasattr(self, "_apply_ai_page_theme"):
            self._apply_ai_page_theme()
        from utils.pointed_tooltip import refresh_pointed_tooltip_theme
        from utils.xiaotai_pointed_tooltip import refresh_xiaotai_pointed_tooltip_theme

        refresh_pointed_tooltip_theme()
        refresh_xiaotai_pointed_tooltip_theme()
        from components.window_controls import WindowControls

        for controls in self.findChildren(WindowControls):
            controls.refresh_theme()
        self.sync_window_chrome_buttons()
        if hasattr(self, "_apply_workspace_pages_theme"):
            self._apply_workspace_pages_theme()

    def set_tray_manager(self, manager) -> None:
        self._tray_manager = manager

    def closeEvent(self, event: QCloseEvent) -> None:
        if hasattr(self, "_persist_alm_filter_state"):
            self._persist_alm_filter_state(immediate=True)
        if self._tray_manager is not None and self._tray_manager.handle_close_event(event):
            if hasattr(self, "_on_hidden_to_tray"):
                self._on_hidden_to_tray()
            return
        if hasattr(self, "_shutdown_runtime_resources"):
            self._shutdown_runtime_resources()
        super().closeEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        new_width = self.width()
        if (
            self.right_stack.currentIndex() == APP_PAGE_ALM
            and getattr(self, "_alm_last_resize_width", None) != new_width
        ):
            self._alm_last_resize_width = new_width
            self._schedule_apply_alm_table_column_widths()
        if getattr(self, "ai_floating_icon", None) is not None:
            if not self.ai_floating_icon.is_desktop_floating():
                self.ai_floating_icon.clamp_in_parent()
            self.ai_floating_icon.raise_()
        self._relayout_xiaotai_popups()

    def sync_window_chrome_buttons(self) -> None:
        from components.window_controls import WindowControls

        for controls in self.findChildren(WindowControls):
            controls.sync_maximize_button()
        if hasattr(self, "_schedule_apply_alm_table_column_widths"):
            QTimer.singleShot(0, self._schedule_apply_alm_table_column_widths)

    def _on_bi_icon_clicked(self) -> None:
        self._switch_page(APP_PAGE_BI, SIDEBAR_BTN_BI)

    def _on_fs_icon_clicked(self) -> None:
        if not getattr(self, "_fs_page_unlocked", False):
            if not WorkspaceAccessDialog.prompt_unlock(self, workspace="FS"):
                return
            self._fs_page_unlocked = True
        self._switch_page(APP_PAGE_FS, SIDEBAR_BTN_FS)

    def _switch_page(self, index: int, button_type: str) -> None:
        if (
            index == APP_PAGE_FS
            and button_type == SIDEBAR_BTN_FS
            and not getattr(self, "_fs_page_unlocked", False)
        ):
            self._on_fs_icon_clicked()
            return
        left_stack = getattr(self, "left_stack", None)
        right_stack = getattr(self, "right_stack", None)
        if (
            left_stack is not None
            and right_stack is not None
            and left_stack.currentIndex() == index
            and right_stack.currentIndex() == index
        ):
            self.sidebar.set_active_button(button_type)
            return

        workspace_pages_ready = getattr(self, "_workspace_pages_ready", {APP_PAGE_ALM})
        needs_deferred_build = (
            index in (APP_PAGE_FS, APP_PAGE_BI)
            and index not in workspace_pages_ready
        )

        if not needs_deferred_build and index in (APP_PAGE_FS, APP_PAGE_BI):
            self._ensure_workspace_page_built(index)

        if left_stack is not None:
            left_stack.setUpdatesEnabled(False)
        if right_stack is not None:
            right_stack.setUpdatesEnabled(False)
        try:
            if left_stack is not None:
                left_stack.setCurrentIndex(index)
            if right_stack is not None:
                right_stack.setCurrentIndex(index)
        finally:
            if left_stack is not None:
                left_stack.setUpdatesEnabled(True)
            if right_stack is not None:
                right_stack.setUpdatesEnabled(True)

        self.sidebar.set_active_button(button_type)
        chat = getattr(self, "_xiaotai_chat", None)
        if chat is not None:
            chat._sync_floating_mascot()
        QTimer.singleShot(0, self._relayout_xiaotai_popups)

        if needs_deferred_build:
            QTimer.singleShot(
                0,
                lambda page_index=index: self._finish_deferred_workspace_page_build(page_index),
            )
            return

        self._run_page_switch_side_effects(index)

    def _finish_deferred_workspace_page_build(self, page_index: int) -> None:
        self._ensure_workspace_page_built(page_index)
        stack = getattr(self, "right_stack", None)
        if stack is None or stack.currentIndex() != page_index:
            return
        self._run_page_switch_side_effects(page_index)

    def _run_page_switch_side_effects(self, index: int) -> None:
        if index == APP_PAGE_ALM:
            QTimer.singleShot(0, self._apply_alm_workspace_on_switch)
        elif index == APP_PAGE_BI:
            self._sync_bi_workspace_on_switch()
            QTimer.singleShot(0, self._apply_bi_page_on_switch)

    def _sync_bi_workspace_on_switch(self) -> None:
        panel = getattr(self, "_bi_left_panel", None)
        shell = getattr(self, "_bi_workspace_shell", None)
        if panel is None or shell is None or not hasattr(panel, "set_selected_preview_index"):
            return
        preview_index = getattr(panel, "_selected_index", 0)
        shell_index = shell._stack.currentIndex() if hasattr(shell, "_stack") else preview_index
        if preview_index == shell_index:
            return
        panel.set_selected_preview_index(preview_index, emit_signal=True)

    def _active_workspace_page(self):
        stack = getattr(self, "right_stack", None)
        if stack is None:
            return getattr(self, "_fs_workspace_page", None)
        index = stack.currentIndex()
        if index == APP_PAGE_BI:
            return getattr(self, "_bi_workspace_page", None)
        if index == APP_PAGE_FS:
            return getattr(self, "_fs_workspace_page", None)
        return getattr(self, "_fs_workspace_page", None)


